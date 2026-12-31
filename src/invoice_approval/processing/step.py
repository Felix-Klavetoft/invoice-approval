from dataclasses import replace
from datetime import timedelta
from typing import NamedTuple
lazy from collections.abc import Callable
lazy from uuid import UUID

import psycopg
from psycopg.rows import scalar_row
from pydantic import TypeAdapter, ValidationError

from invoice_approval.approval import NOTHING_READ
from invoice_approval.database import transaction
from invoice_approval.matching import match_invoice, save_values
from invoice_approval.processing.turns import (
    MOST_TRIES,
    MOST_TRIES_TO_CHECK,
    PAUSES,
    Turn,
    give_back,
    put_off,
    take_turn,
)
from invoice_approval.reading.document_check import DocumentCheck, check_document
from invoice_approval.reading.known_text import find_other_texts
from invoice_approval.reading.reader import (
    Companies,
    InvoiceReading,
    Missing,
    NextStep,
    NotFinishedError,
    NotReadError,
    WhyMissing,
    words_in,
)
from invoice_approval.records import Text
from invoice_approval.rules import DocumentFault, NotRead
from invoice_approval.sources import save_sources, take_from
lazy from invoice_approval.reading.known_text import OwnCompany
lazy from invoice_approval.reading.reader import Reader

CALLER = "processing"
NEVER_READ = frozenset({DocumentFault.HIDDEN_TEXT, DocumentFault.NOT_READABLE})
NOT_FINISHED = DocumentCheck(None, (DocumentFault.CHECK_NOT_FINISHED,))
ACCOUNTS = TypeAdapter(tuple[Text, ...])


class Outcome(NamedTuple):
    invoice_id: UUID
    about: str
    is_put_off: bool = False
    settings_are_wrong: bool = False


class BrokenError(Exception):
    pass


class Loaded(NamedTuple):
    pdf: bytes
    companies: Companies
    own: OwnCompany


class OtherSuppliersError(Exception):
    pass


def process_next(reader: Reader, own: OwnCompany) -> Outcome | None:
    with transaction(CALLER) as connection:
        turn = take_turn(connection)
    if turn is None:
        return None
    check: DocumentCheck | None = None
    try:
        loaded = without_details(lambda: load(turn, own))
        check = without_details(lambda: check_document(loaded.pdf))
        return without_details(lambda: read_and_match(turn, check, reader, loaded))
    except BrokenError as error:
        fault = f"It stopped with {error}."
    except NotFinishedError as error:
        fault = error.why.message
    except KeyboardInterrupt:
        with transaction(CALLER) as connection:
            give_back(connection, turn)
        raise
    return try_again(turn, check, fault)


def without_details[Answer](work: Callable[[], Answer]) -> Answer:
    try:
        return work()
    except psycopg.OperationalError, NotFinishedError:
        raise
    except Exception as error:
        raise BrokenError(type(error).__name__) from error


def load(turn: Turn, own: OwnCompany) -> Loaded:
    with transaction(CALLER) as connection:
        pdf = read_pdf(connection, turn.invoice_id)
        companies = Companies(own.names, read_supplier_names(connection))
        return Loaded(pdf, companies, own)


def read_and_match(
    turn: Turn,
    check: DocumentCheck,
    reader: Reader,
    loaded: Loaded,
) -> Outcome:
    pdf, companies, own = loaded
    if NEVER_READ.intersection(check.document_faults or ()):
        return save(turn, check, None)
    if turn.tries > MOST_TRIES:
        return save(turn, check, NotRead.READER_DID_NOT_ANSWER)
    try:
        reading = reader.read(pdf, companies)
        other_texts = find_other_texts(pdf, reading, check.bank_accounts, own)
    except NotReadError as error:
        if error.why.next_step is NextStep.SEND_TO_PERSON:
            return save(turn, check, NotRead.READER_CANNOT_READ)
        outcome = try_again(turn, check, error.why.message)
        is_wrong = error.why.next_step is NextStep.CORRECT_SETTINGS
        return outcome._replace(settings_are_wrong=is_wrong)
    try:
        return save(turn, check, reading, other_texts, companies.supplier_names)
    except OtherSuppliersError:
        return read_again(turn, check, reading, other_texts)


def read_again(
    turn: Turn,
    check: DocumentCheck,
    reading: InvoiceReading,
    other_texts: tuple[str, ...],
) -> Outcome:
    fault = "The names of the suppliers changed while the invoice was read."
    if turn.tries < MOST_TRIES:
        with transaction(CALLER) as connection:
            put_off(connection, turn, timedelta(0))
        return Outcome(turn.invoice_id, f"{fault} It is read again")
    without_supplier = replace(reading, supplier=Missing(WhyMissing.NO_SOURCE))
    outcome = save(turn, check, without_supplier, other_texts)
    return outcome._replace(about=f"{fault} {outcome.about}")


def try_again(turn: Turn, check: DocumentCheck | None, fault: str) -> Outcome:
    if turn.tries < MOST_TRIES:
        pause = PAUSES[turn.tries - 1]
        next_try = f"Try {turn.tries} of {MOST_TRIES}, the next one in {pause}"
    elif check is None and turn.tries < MOST_TRIES_TO_CHECK:
        pause = PAUSES[-1]
        next_try = (
            "The file is not checked, so no person gets the invoice yet. The next try"
            f" is in {pause}"
        )
    else:
        outcome = (
            save(turn, NOT_FINISHED, None)
            if check is None
            else save(turn, check, NotRead.READER_DID_NOT_ANSWER)
        )
        return outcome._replace(about=f"{fault} {outcome.about}")
    with transaction(CALLER) as connection:
        put_off(connection, turn, pause)
    return Outcome(turn.invoice_id, f"{fault} {next_try}", is_put_off=True)


def save(
    turn: Turn,
    check: DocumentCheck,
    result: InvoiceReading | NotRead | None,
    other_texts: tuple[str, ...] | None = None,
    read_with: tuple[str, ...] | None = None,
) -> Outcome:
    taken = take_from(result) if isinstance(result, InvoiceReading) else None
    values = NOTHING_READ.model_copy(
        update={
            **({} if taken is None else dict(taken.values)),
            "bank_accounts": usable(check.bank_accounts),
            "document_faults": check.document_faults,
            "not_read": result if isinstance(result, NotRead) else None,
            "other_texts": other_texts,
        },
    )
    with transaction(CALLER) as connection:
        is_first = save_values(connection, turn.invoice_id, values)
        if is_first and taken is not None:
            save_sources(connection, turn.invoice_id, taken.sources)
        matching = match_invoice(connection, turn.invoice_id)
        if is_first and read_with not in {None, read_supplier_names(connection)}:
            raise OtherSuppliersError
        state = read_state(connection, turn.invoice_id)
    reasons = () if matching is None else matching.reasons
    return Outcome(turn.invoice_id, ", ".join([state, *reasons]))


def usable(accounts: tuple[str, ...] | None) -> tuple[str, ...] | None:
    if accounts is None:
        return None
    try:
        return ACCOUNTS.validate_python(accounts)
    except ValidationError:
        return None


def read_pdf(connection: psycopg.Connection, invoice_id: UUID) -> bytes:
    [pdf] = connection.cursor(row_factory=scalar_row).execute(
        """
        SELECT content FROM documents JOIN invoices ON documents.id = document_id
        WHERE invoices.id = %s
        """,
        [invoice_id],
    )
    return pdf


def read_supplier_names(connection: psycopg.Connection) -> tuple[str, ...]:
    names = connection.cursor(row_factory=scalar_row).execute(
        "SELECT name FROM suppliers ORDER BY id",
    )
    return tuple(name for name in names if words_in(name))


def read_state(connection: psycopg.Connection, invoice_id: UUID) -> str:
    [state] = connection.cursor(row_factory=scalar_row).execute(
        "SELECT state::text FROM invoices WHERE id = %s",
        [invoice_id],
    )
    return state

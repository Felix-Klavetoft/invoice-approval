import hashlib
import json
from copy import deepcopy
from datetime import date
from typing import Annotated, NamedTuple, override
lazy from datetime import datetime
lazy from decimal import Decimal
lazy from uuid import UUID

from psycopg.rows import class_row, scalar_row
from pydantic import AfterValidator, Field, model_validator
lazy import psycopg
lazy from pydantic import GetJsonSchemaHandler, JsonValue
lazy from pydantic.json_schema import JsonSchemaValue
lazy from pydantic_core import CoreSchema

from invoice_approval.database import require_read_committed
from invoice_approval.matching import (
    approve,
    lock_records,
    match_invoice,
    save_state,
)
from invoice_approval.records import (
    MOST_LINES,
    Currency,
    Invoice,
    InvoiceState,
    NotAcceptedError,
    Record,
    SavedPurchaseOrder,
    SavedSupplier,
    Text,
    Viewer,
    read_invoice,
    read_purchase_order,
)
from invoice_approval.rules import (
    A_PERSON_MAY_ACCEPT,
    RULES_VERSION,
    Amount,
    InvoiceLine,
    InvoiceValues,
    Match,
    Reason,
    SavedRecords,
    WrittenDate,
    can_only_be_rejected,
    find_unknown_texts,
    is_same_account,
    match,
    people_needed,
)
from invoice_approval.sources import (
    ValueSources,
    after_correction,
    read_sources,
    save_sources,
)

NOTHING_READ = InvoiceValues(
    supplier=None,
    invoice_number=None,
    order_number=None,
    date=None,
    currency=None,
    lines=(),
    tax=None,
    total=None,
    bank_accounts=None,
    document_faults=None,
)

EARLIEST_DATE = date(2000, 1, 1)

type Version = Annotated[int, Field(strict=True, gt=0)]


def without_empty_texts(sent: JsonValue) -> JsonValue:
    match sent:
        case "":
            return None
        case dict():
            return {name: without_empty_texts(value) for name, value in sent.items()}
        case list():
            return [without_empty_texts(value) for value in sent]
        case _:
            return sent


def late_enough(written: date) -> date:
    if written < EARLIEST_DATE:
        message = f"must be {EARLIEST_DATE} or later"
        raise ValueError(message)
    return written


def or_empty_text(schema: JsonSchemaValue) -> JsonSchemaValue:
    for field in schema["properties"].values():
        if {"type": "null"} in field.get("anyOf", ()):
            field["anyOf"].insert(-1, {"type": "string", "const": ""})
    return schema


class CorrectedLine(InvoiceLine):
    description: Text | None


class CorrectedValues(Record):
    supplier: Text | None
    invoice_number: Text | None
    order_number: Text | None
    date: Annotated[
        Annotated[WrittenDate, AfterValidator(late_enough)] | None,
        Field(description=f"The date of issue, not before {EARLIEST_DATE}."),
    ]
    currency: Currency | None
    lines: Annotated[tuple[CorrectedLine, ...], Field(max_length=MOST_LINES)]
    tax: Amount | None
    total: Amount | None

    @model_validator(mode="before")
    @classmethod
    def read_empty_texts(cls, sent: JsonValue) -> JsonValue:
        return without_empty_texts(sent)

    @classmethod
    @override
    def __get_pydantic_json_schema__(
        cls,
        core_schema: CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        reference = handler(core_schema)
        schema = or_empty_text(handler.resolve_ref_schema(reference))
        lines = schema["properties"]["lines"]
        lines["items"] = or_empty_text(
            deepcopy(handler.resolve_ref_schema(lines["items"])),
        )
        return reference


class Correction(Record):
    invoice_version: Version
    values: CorrectedValues


class Approval(Record):
    invoice_version: Version
    purchase_order_version: Version
    supplier_version: Version
    rules_version: Version
    accepted_reasons: frozenset[Reason]
    texts_fingerprint: str


class Rejection(Record):
    invoice_version: Version
    reason: Text


class WaitingInvoice(Record):
    id: UUID
    version: int
    responsible: UUID | None
    supplier: str | None
    invoice_number: str | None
    order_number: str | None
    date: date | None
    currency: str | None
    total: Amount | None
    waiting_since: datetime
    reasons: tuple[Reason, ...]


class LineLeft(Record):
    line_number: int
    quantity_left: Decimal


class Review(Record):
    reasons: tuple[Reason, ...]
    unknown_texts: tuple[str, ...]
    texts_fingerprint: str
    acceptable_reasons: tuple[Reason, ...]
    can_only_be_rejected: bool
    rules_version: int
    purchase_order: SavedPurchaseOrder | None
    left_on_order: tuple[LineLeft, ...]
    supplier: SavedSupplier | None
    people_needed: int
    approved_by: tuple[str, ...]


class OpenedInvoice(Invoice):
    values: InvoiceValues | None
    sources: ValueSources | None
    review: Review | None


class Decided(Record):
    id: UUID
    version: int
    state: InvoiceState


class LockedInvoice(NamedTuple):
    id: UUID
    version: int
    state: InvoiceState
    read_values: JsonValue

    def values(self) -> InvoiceValues:
        if self.read_values is None:
            return NOTHING_READ
        return InvoiceValues.model_validate(self.read_values)


class Comparison(NamedTuple):
    invoice: LockedInvoice
    saved: SavedRecords
    outcome: Match
    unknown_texts: tuple[str, ...]


def list_waiting(
    connection: psycopg.Connection,
    viewer: Viewer,
) -> list[WaitingInvoice]:
    return (
        connection.cursor(row_factory=class_row(WaitingInvoice))
        .execute(
            """
            SELECT id, version, responsible, read_values ->> 'supplier' AS supplier,
                read_values ->> 'invoice_number' AS invoice_number,
                read_values ->> 'order_number' AS order_number,
                read_values ->> 'date' AS date, read_values ->> 'currency' AS currency,
                read_values ->> 'total' AS total, (
                    SELECT min(changed_at) FROM history
                    WHERE table_name = 'invoices' AND record_id = invoices.id
                        AND new_value ->> 'state' = 'waiting_for_person'
                ) AS waiting_since, coalesce((
                    SELECT reasons FROM matchings WHERE invoice_id = invoices.id
                    ORDER BY invoice_version DESC LIMIT 1
                ), '{}') AS reasons
            FROM invoices
            WHERE state = 'waiting_for_person'
                AND (%(sees_all)s OR responsible = %(user_id)s)
            ORDER BY id
            """,
            viewer._asdict(),
        )
        .fetchall()
    )


def read_file(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
) -> bytes | None:
    return (
        connection.cursor(row_factory=scalar_row)
        .execute(
            """
            SELECT content FROM documents JOIN invoices ON documents.id = document_id
            WHERE invoices.id = %(invoice_id)s
                AND (%(sees_all)s OR responsible = %(user_id)s)
            """,
            {"invoice_id": invoice_id, **viewer._asdict()},
        )
        .fetchone()
    )


def open_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
) -> OpenedInvoice | None:
    locked = lock_invoice(connection, invoice_id, viewer)
    invoice = read_invoice(connection, invoice_id, viewer)
    if locked is None or invoice is None:
        return None
    waits = locked.state == "waiting_for_person"
    return OpenedInvoice(
        **dict(invoice),
        values=None if locked.read_values is None else locked.values(),
        sources=read_sources(connection, invoice_id),
        review=review(connection, locked) if waits else None,
    )


def review(connection: psycopg.Connection, invoice: LockedInvoice) -> Review:
    comparison = compare(connection, invoice)
    order, supplier = comparison.saved.order, comparison.saved.supplier
    shown = None if order is None else read_purchase_order(connection, order.id)
    left: tuple[LineLeft, ...] = ()
    if order is not None and shown is not None:
        left = tuple(
            LineLeft(line_number=line.line_number, quantity_left=locked.quantity_left)
            for line, locked in zip(shown.lines, order.lines, strict=True)
        )
    reasons = comparison.outcome.reasons
    return Review(
        reasons=reasons,
        unknown_texts=comparison.unknown_texts,
        texts_fingerprint=fingerprint(comparison.unknown_texts),
        acceptable_reasons=tuple(
            reason for reason in reasons if reason in A_PERSON_MAY_ACCEPT
        ),
        can_only_be_rejected=can_only_be_rejected(invoice.values()),
        rules_version=RULES_VERSION,
        purchase_order=shown,
        left_on_order=left,
        supplier=None if supplier is None else read_supplier(connection, supplier.id),
        people_needed=people_needed(invoice.values()),
        approved_by=approved_by(connection, comparison),
    )


def correct_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
    correction: Correction,
) -> Decided | None:
    invoice = lock_waiting(connection, invoice_id, viewer, correction.invoice_version)
    if invoice is None:
        return None
    found = invoice.values()
    values = InvoiceValues(
        **correction.values.model_dump(),
        bank_accounts=found.bank_accounts,
        document_faults=found.document_faults,
        other_texts=found.other_texts,
    )
    connection.execute(
        "UPDATE invoices SET read_values = %s, state = 'read' WHERE id = %s",
        [values.model_dump_json(), invoice_id],
    )
    save_sources(
        connection,
        invoice_id,
        after_correction(
            found,
            read_sources(connection, invoice_id),
            values,
            read_caller(connection),
        ),
    )
    matching = match_invoice(connection, invoice_id)
    if matching is not None and not matching.reasons:
        refuse_who_changed_the_account(connection, matching.supplier_id)
    return read_decided(connection, invoice_id)


def approve_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
    approval: Approval,
) -> Decided | None:
    invoice = lock_waiting(connection, invoice_id, viewer, approval.invoice_version)
    if invoice is None:
        return None
    comparison = compare(connection, invoice)
    refuse_unless_as_seen(comparison, approval)
    refuse_a_number_without_letters(connection, invoice.values().invoice_number)
    supplier = comparison.saved.supplier
    refuse_who_changed_the_account(connection, supplier.id if supplier else None)
    needed = people_needed(invoice.values())
    save_approval(connection, comparison, needed)
    if len(approved_by(connection, comparison)) >= needed:
        approve(connection, invoice_id, comparison.saved, comparison.outcome.uses)
    return read_decided(connection, invoice_id)


def reject_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
    rejection: Rejection,
) -> Decided | None:
    invoice = lock_waiting(connection, invoice_id, viewer, rejection.invoice_version)
    if invoice is None:
        return None
    saved = lock_records(connection, invoice_id, invoice.values())
    save_state(connection, invoice_id, "rejected", saved, rejection.reason)
    return read_decided(connection, invoice_id)


def lock_waiting(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
    seen_version: int,
) -> LockedInvoice | None:
    invoice = lock_invoice(connection, invoice_id, viewer)
    if invoice is None:
        return None
    if invoice.state != "waiting_for_person":
        message = f"The invoice does not wait for a person. It is {invoice.state}."
        raise NotAcceptedError(message)
    if invoice.version != seen_version:
        message = f"The invoice now has version {invoice.version}. Open it again."
        raise NotAcceptedError(message)
    return invoice


def lock_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
) -> LockedInvoice | None:
    require_read_committed(connection)
    return (
        connection.cursor(row_factory=class_row(LockedInvoice))
        .execute(
            """
            SELECT id, version, state, read_values FROM invoices
            WHERE id = %(invoice_id)s AND (%(sees_all)s OR responsible = %(user_id)s)
            FOR UPDATE
            """,
            {"invoice_id": invoice_id, **viewer._asdict()},
        )
        .fetchone()
    )


def compare(connection: psycopg.Connection, invoice: LockedInvoice) -> Comparison:
    values = invoice.values()
    saved = lock_records(connection, invoice.id, values)
    return Comparison(
        invoice,
        saved,
        match(values, saved, A_PERSON_MAY_ACCEPT),
        find_unknown_texts(values, saved.supplier),
    )


def fingerprint(texts: tuple[str, ...]) -> str:
    return hashlib.sha256(json.dumps(texts).encode()).hexdigest()


def refuse_unless_as_seen(comparison: Comparison, approval: Approval) -> None:
    order, supplier = comparison.saved.order, comparison.saved.supplier
    reasons = comparison.outcome.reasons
    unsolved = [reason for reason in reasons if reason not in A_PERSON_MAY_ACCEPT]
    if unsolved:
        message = f"Nobody can accept these reasons: {', '.join(unsolved)}."
        raise NotAcceptedError(message)
    if (
        order is None
        or supplier is None
        or order.version != approval.purchase_order_version
        or supplier.version != approval.supplier_version
        or approval.rules_version != RULES_VERSION
    ):
        message = "The order, the supplier or the rules have changed. Open it again."
        raise NotAcceptedError(message)
    if approval.texts_fingerprint != fingerprint(comparison.unknown_texts):
        message = "The texts that are not known have changed. Open it again."
        raise NotAcceptedError(message)
    if approval.accepted_reasons != frozenset(reasons):
        message = f"Name exactly these reasons: {', '.join(reasons) or 'none'}."
        raise NotAcceptedError(message)


def refuse_a_number_without_letters(
    connection: psycopg.Connection,
    invoice_number: str | None,
) -> None:
    [is_empty] = connection.cursor(row_factory=scalar_row).execute(
        "SELECT coalesce(cleaned(%s), '') = ''",
        [invoice_number],
    )
    if is_empty:
        message = "The invoice number has no letter or digit to compare. Correct it."
        raise NotAcceptedError(message)


def refuse_who_changed_the_account(
    connection: psycopg.Connection,
    supplier_id: UUID | None,
) -> None:
    changes = connection.execute(
        """
        SELECT old_value ->> 'bank_account', new_value ->> 'bank_account', bank_account
        FROM history JOIN suppliers ON suppliers.id = record_id
        WHERE table_name = 'suppliers' AND record_id = %s
            AND who = current_setting('invoicing.caller')
            AND old_value ->> 'bank_account' <> new_value ->> 'bank_account'
        """,
        [supplier_id],
    )
    if any(
        is_same_account(given, current) and not is_same_account(before, given)
        for before, given, current in changes
    ):
        message = (
            "You changed the supplier's bank account to the one it has now. Another"
            " person has to approve its invoices."
        )
        raise NotAcceptedError(message)


def save_approval(
    connection: psycopg.Connection,
    comparison: Comparison,
    needed: int,
) -> None:
    people = approved_by(connection, comparison)
    if read_caller(connection) in people:
        if len(people) >= needed:
            return
        message = "You have already approved this version. Another person has to."
        raise NotAcceptedError(message)
    connection.execute(
        """
        INSERT INTO approvals (invoice_id, invoice_version, purchase_order_id,
            purchase_order_version, supplier_id, supplier_version, rules_version,
            accepted_reasons, accepted_texts)
        VALUES (%(invoice_id)s, %(invoice_version)s, %(purchase_order_id)s,
            %(purchase_order_version)s, %(supplier_id)s, %(supplier_version)s,
            %(rules_version)s, %(accepted_reasons)s,
            %(accepted_texts)s)
        """,
        versions_of(comparison),
    )


def approved_by(
    connection: psycopg.Connection,
    comparison: Comparison,
) -> tuple[str, ...]:
    people = connection.cursor(row_factory=scalar_row).execute(
        """
        SELECT who FROM approvals
        WHERE invoice_id = %(invoice_id)s AND invoice_version = %(invoice_version)s
            AND purchase_order_id = %(purchase_order_id)s
            AND purchase_order_version = %(purchase_order_version)s
            AND supplier_id = %(supplier_id)s
            AND supplier_version = %(supplier_version)s
            AND rules_version = %(rules_version)s
            AND accepted_reasons @> %(accepted_reasons)s::text[]
            AND accepted_texts @> %(accepted_texts)s::text[]
        GROUP BY who ORDER BY min(id::text)
        """,
        versions_of(comparison),
    )
    return tuple(people)


def versions_of(comparison: Comparison) -> dict[str, object]:
    order, supplier = comparison.saved.order, comparison.saved.supplier
    return {
        "invoice_id": comparison.invoice.id,
        "invoice_version": comparison.invoice.version,
        "purchase_order_id": None if order is None else order.id,
        "purchase_order_version": None if order is None else order.version,
        "supplier_id": None if supplier is None else supplier.id,
        "supplier_version": None if supplier is None else supplier.version,
        "rules_version": RULES_VERSION,
        "accepted_reasons": list(comparison.outcome.reasons),
        "accepted_texts": list(comparison.unknown_texts),
    }


def read_supplier(connection: psycopg.Connection, supplier_id: UUID) -> SavedSupplier:
    [supplier] = connection.cursor(row_factory=class_row(SavedSupplier)).execute(
        """
        SELECT id, version, supplier_number, name, bank_account, street, town, email
        FROM suppliers WHERE id = %s
        """,
        [supplier_id],
    )
    return supplier


def read_caller(connection: psycopg.Connection) -> str:
    [caller] = connection.cursor(row_factory=scalar_row).execute(
        "SELECT current_setting('invoicing.caller')",
    )
    return caller


def read_decided(connection: psycopg.Connection, invoice_id: UUID) -> Decided:
    [decided] = connection.cursor(row_factory=class_row(Decided)).execute(
        "SELECT id, version, state FROM invoices WHERE id = %s",
        [invoice_id],
    )
    return decided

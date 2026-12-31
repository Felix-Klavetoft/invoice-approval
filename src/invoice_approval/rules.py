import re
import unicodedata
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from enum import StrEnum
from string import ascii_lowercase, ascii_uppercase
from typing import Annotated, NamedTuple
lazy from collections.abc import Iterator, Sequence
lazy from uuid import UUID

from pydantic import BeforeValidator, Field, PlainSerializer

from invoice_approval.confidence import Confidence
from invoice_approval.records import Currency, Record, SavedText, words_of

RULES_VERSION = 4
SURE_ENOUGH = frozenset({Confidence.HIGH, Confidence.MEDIUM})
ROUNDING = Decimal("0.005")
LARGEST_TAX_SHARE = Decimal("0.27")
TOTAL_FOR_A_PERSON = Decimal(5000)
TOTAL_FOR_TWO_PEOPLE = Decimal(10000)
ONE_CHECK_IN = 20
DIGITS_IN_AN_AMOUNT = 28
DIGITS_IN_A_SUM = 6 * DIGITS_IN_AN_AMOUNT
WRITTEN_DATE = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")
ASCII_UPPERCASE = str.maketrans(ascii_lowercase, ascii_uppercase)


class DocumentFault(StrEnum):
    CREDIT_NOTE = "credit_note"
    SEVERAL_INVOICES = "several_invoices"
    HIDDEN_TEXT = "hidden_text"
    NOT_READABLE = "not_readable"
    PAYMENT_MADE = "payment_made"
    CHECK_NOT_FINISHED = "check_not_finished"


NEVER_APPROVED = frozenset(
    {DocumentFault.CREDIT_NOTE, DocumentFault.CHECK_NOT_FINISHED},
)


class NotRead(StrEnum):
    READER_CANNOT_READ = "reader_cannot_read"
    READER_DID_NOT_ANSWER = "reader_did_not_answer"


class Reason(StrEnum):
    CREDIT_NOTE = "credit_note"
    SEVERAL_INVOICES = "several_invoices"
    HIDDEN_TEXT = "hidden_text"
    NOT_READABLE = "not_readable"
    PAYMENT_MADE = "payment_made"
    CHECK_NOT_FINISHED = "check_not_finished"
    DOCUMENT_NOT_CHECKED = "document_not_checked"
    READER_CANNOT_READ = "reader_cannot_read"
    READER_DID_NOT_ANSWER = "reader_did_not_answer"
    UNKNOWN_TEXT = "unknown_text"
    TEXTS_NOT_CHECKED = "texts_not_checked"
    SUPPLIER_MISSING = "supplier_missing"
    INVOICE_NUMBER_MISSING = "invoice_number_missing"
    ORDER_NUMBER_MISSING = "order_number_missing"
    DATE_MISSING = "date_missing"
    CURRENCY_MISSING = "currency_missing"
    LINES_MISSING = "lines_missing"
    LINE_VALUE_MISSING = "line_value_missing"
    TAX_MISSING = "tax_missing"
    TOTAL_MISSING = "total_missing"
    SUPPLIER_UNSURE = "supplier_unsure"
    INVOICE_NUMBER_UNSURE = "invoice_number_unsure"
    ORDER_NUMBER_UNSURE = "order_number_unsure"
    DATE_UNSURE = "date_unsure"
    CURRENCY_UNSURE = "currency_unsure"
    LINE_VALUE_UNSURE = "line_value_unsure"
    TAX_UNSURE = "tax_unsure"
    TOTAL_UNSURE = "total_unsure"
    INVOICE_NUMBER_UNCLEAR = "invoice_number_unclear"
    SUPPLIER_UNKNOWN = "supplier_unknown"
    SUPPLIER_UNCERTAIN = "supplier_uncertain"
    PURCHASE_ORDER_UNKNOWN = "purchase_order_unknown"
    SUPPLIER_DIFFERS = "supplier_differs"
    CURRENCY_DIFFERS = "currency_differs"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    SAME_NUMBER_REJECTED = "same_number_rejected"
    BANK_ACCOUNT_NOT_KNOWN = "bank_account_not_known"
    BANK_ACCOUNT_DIFFERS = "bank_account_differs"
    BANK_ACCOUNT_CHANGED = "bank_account_changed"
    LINE_NOT_ON_ORDER = "line_not_on_order"
    LINE_UNCERTAIN = "line_uncertain"
    PRICE_DIFFERS = "price_differs"
    NOT_ENOUGH_LEFT = "not_enough_left"
    AMOUNT_NOT_POSITIVE = "amount_not_positive"
    LINE_SUM_WRONG = "line_sum_wrong"
    TOTAL_WRONG = "total_wrong"
    TAX_TOO_HIGH = "tax_too_high"
    TOTAL_TOO_LARGE = "total_too_large"


A_PERSON_MAY_ACCEPT = frozenset(
    {
        Reason.SEVERAL_INVOICES,
        Reason.HIDDEN_TEXT,
        Reason.NOT_READABLE,
        Reason.PAYMENT_MADE,
        Reason.DOCUMENT_NOT_CHECKED,
        Reason.UNKNOWN_TEXT,
        Reason.TEXTS_NOT_CHECKED,
        Reason.SUPPLIER_UNSURE,
        Reason.INVOICE_NUMBER_UNSURE,
        Reason.ORDER_NUMBER_UNSURE,
        Reason.DATE_UNSURE,
        Reason.CURRENCY_UNSURE,
        Reason.LINE_VALUE_UNSURE,
        Reason.TAX_UNSURE,
        Reason.TOTAL_UNSURE,
        Reason.INVOICE_NUMBER_UNCLEAR,
        Reason.SUPPLIER_UNCERTAIN,
        Reason.SAME_NUMBER_REJECTED,
        Reason.BANK_ACCOUNT_NOT_KNOWN,
        Reason.BANK_ACCOUNT_CHANGED,
        Reason.TAX_TOO_HIGH,
        Reason.TOTAL_TOO_LARGE,
    },
)


def exact_amount(value: object) -> object:
    if isinstance(value, Decimal) or (
        isinstance(value, str) and value.isascii() and "_" not in value
    ):
        return value
    message = 'must be text such as "1250.50"'
    raise ValueError(message)


def plain_digits(amount: Decimal) -> str:
    return format(amount, "f") if amount else "0"


def written_date(value: object) -> object:
    if isinstance(value, date) or (
        isinstance(value, str) and WRITTEN_DATE.fullmatch(value)
    ):
        return value
    message = 'must be text such as "2026-03-14"'
    raise ValueError(message)


type Amount = Annotated[
    Decimal,
    BeforeValidator(exact_amount, json_schema_input_type=str),
    Field(max_digits=DIGITS_IN_AN_AMOUNT),
    PlainSerializer(plain_digits, when_used="json"),
]
type WrittenDate = Annotated[date, BeforeValidator(written_date)]


class InvoiceLine(Record):
    description: SavedText | None
    quantity: Amount | None
    unit_price: Amount | None
    amount: Amount | None


class WrittenValues(Record):
    supplier: SavedText | None
    invoice_number: SavedText | None
    order_number: SavedText | None
    date: WrittenDate | None
    currency: Currency | None
    lines: tuple[InvoiceLine, ...]
    tax: Amount | None
    total: Amount | None


class InvoiceValues(WrittenValues):
    bank_accounts: tuple[SavedText, ...] | None
    document_faults: tuple[DocumentFault, ...] | None
    not_read: NotRead | None = None
    other_texts: tuple[SavedText, ...] | None = None


class OrderLine(NamedTuple):
    id: UUID
    description: str
    unit_price: Decimal
    quantity_left: Decimal


class Order(NamedTuple):
    id: UUID
    version: int
    supplier_id: UUID
    currency: str
    responsible: UUID | None
    lines: tuple[OrderLine, ...]


class KnownSupplier(NamedTuple):
    id: UUID
    version: int
    name: str
    bank_account: str
    is_named: bool
    street: str | None = None
    town: str | None = None
    email: str | None = None


class SavedRecords(NamedTuple):
    order: Order | None
    supplier: KnownSupplier | None
    several_have_the_name: bool
    same_number_exists: bool
    same_number_rejected: bool
    account_changed: bool
    unsure_values: tuple[Reason, ...]


class LineUse(NamedTuple):
    order_line_id: UUID
    quantity: Decimal


class Match(NamedTuple):
    reasons: tuple[Reason, ...]
    uses: tuple[LineUse, ...]


def match(
    invoice: InvoiceValues,
    saved: SavedRecords,
    accepted: frozenset[Reason] = frozenset(),
) -> Match:
    with localcontext(prec=DIGITS_IN_A_SUM):
        return _match_exactly(invoice, saved, accepted)


def _match_exactly(
    invoice: InvoiceValues,
    saved: SavedRecords,
    accepted: frozenset[Reason],
) -> Match:
    reasons = [
        *_of_the_document(invoice),
        *_of_the_texts(invoice, saved.supplier),
        *_missing(invoice),
        *saved.unsure_values,
        *_of_the_records(invoice, saved),
        *_of_the_bank_account(invoice, saved),
        *_of_the_amounts(invoice),
    ]
    uses: tuple[LineUse, ...] = ()
    if saved.order is not None:
        line_reasons, uses = _match_lines(invoice.lines, saved.order.lines)
        reasons += line_reasons
    may_use = accepted.issuperset(reasons)
    return Match(tuple(dict.fromkeys(reasons)), uses if may_use else ())


def people_needed(invoice: InvoiceValues) -> int:
    if invoice.total is None or invoice.total < TOTAL_FOR_TWO_PEOPLE:
        return 1
    return 2


def can_only_be_rejected(invoice: InvoiceValues) -> bool:
    accounts = {_compact(account) for account in invoice.bank_accounts or ()}
    faults = NEVER_APPROVED.intersection(invoice.document_faults or ())
    return bool(faults) or len(accounts) > 1


def is_same_account(one: str, other: str) -> bool:
    return _compact(one) == _compact(other)


def choose_supplier(
    order: Order | None,
    suppliers: Sequence[KnownSupplier],
) -> KnownSupplier | None:
    named = [supplier for supplier in suppliers if supplier.is_named]
    of_order = [
        supplier
        for supplier in suppliers
        if order is not None and supplier.id == order.supplier_id
    ]
    named_of_order = [supplier for supplier in named if supplier in of_order]
    for choice in (named_of_order, named, of_order):
        if len(choice) == 1:
            return choice[0]
    return None


def have_one_name(suppliers: Sequence[KnownSupplier]) -> bool:
    return sum(supplier.is_named for supplier in suppliers) > 1


def find_unknown_texts(
    invoice: InvoiceValues,
    supplier: KnownSupplier | None,
) -> tuple[str, ...]:
    known = _texts_of(supplier) if supplier else frozenset[str]()
    return tuple(text for text in invoice.other_texts or () if plain(text) not in known)


def _texts_of(supplier: KnownSupplier) -> frozenset[str]:
    street, town = supplier.street, supplier.town
    in_one_line = f"{street}, {town}" if street and town else None
    texts = (supplier.name, street, town, supplier.email, in_one_line)
    return frozenset(plain(text) for text in texts if text and has_a_letter(text))


def plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def has_a_letter(text: str) -> bool:
    return any(map(str.isalpha, text))


def is_picked_for_check(invoice_id: UUID) -> bool:
    return invoice_id.int % ONE_CHECK_IN == 0


def _of_the_document(invoice: InvoiceValues) -> Iterator[Reason]:
    if invoice.document_faults is None:
        yield Reason.DOCUMENT_NOT_CHECKED
    else:
        yield from map(Reason, invoice.document_faults)
    if invoice.not_read is not None:
        yield Reason(invoice.not_read)


def _of_the_texts(
    invoice: InvoiceValues,
    supplier: KnownSupplier | None,
) -> Iterator[Reason]:
    if invoice.other_texts is None:
        yield Reason.TEXTS_NOT_CHECKED
    elif find_unknown_texts(invoice, supplier):
        yield Reason.UNKNOWN_TEXT


def _missing(invoice: InvoiceValues) -> Iterator[Reason]:
    required = {
        Reason.SUPPLIER_MISSING: invoice.supplier,
        Reason.INVOICE_NUMBER_MISSING: invoice.invoice_number,
        Reason.ORDER_NUMBER_MISSING: invoice.order_number,
        Reason.DATE_MISSING: invoice.date,
        Reason.CURRENCY_MISSING: invoice.currency,
        Reason.LINES_MISSING: invoice.lines or None,
        Reason.TAX_MISSING: invoice.tax,
        Reason.TOTAL_MISSING: invoice.total,
    }
    for reason, value in required.items():
        if value is None:
            yield reason
    for line in invoice.lines:
        if None in (line.description, line.quantity, line.unit_price, line.amount):
            yield Reason.LINE_VALUE_MISSING


def _of_the_records(
    invoice: InvoiceValues,
    saved: SavedRecords,
) -> Iterator[Reason]:
    order, supplier = saved.order, saved.supplier
    if invoice.invoice_number is not None and not _is_clear(invoice.invoice_number):
        yield Reason.INVOICE_NUMBER_UNCLEAR
    if invoice.supplier is not None and not (supplier and supplier.is_named):
        yield Reason.SUPPLIER_UNKNOWN
    if saved.several_have_the_name:
        yield Reason.SUPPLIER_UNCERTAIN
    if saved.same_number_exists:
        yield Reason.POSSIBLE_DUPLICATE
    if saved.same_number_rejected:
        yield Reason.SAME_NUMBER_REJECTED
    if order is None:
        if invoice.order_number is not None:
            yield Reason.PURCHASE_ORDER_UNKNOWN
        return
    if supplier is not None and supplier.id != order.supplier_id:
        yield Reason.SUPPLIER_DIFFERS
    if invoice.currency not in {None, order.currency}:
        yield Reason.CURRENCY_DIFFERS


def _is_clear(number: str) -> bool:
    kept = [
        mark
        for mark in number
        if mark.isalnum() or unicodedata.category(mark).startswith("M")
    ]
    return kept != [] and all(mark.isascii() for mark in kept)


def _of_the_bank_account(
    invoice: InvoiceValues,
    saved: SavedRecords,
) -> Iterator[Reason]:
    supplier = saved.supplier
    if saved.account_changed:
        yield Reason.BANK_ACCOUNT_CHANGED
    if not invoice.bank_accounts:
        yield Reason.BANK_ACCOUNT_NOT_KNOWN
    elif supplier is not None:
        accounts = {_compact(account) for account in invoice.bank_accounts}
        if accounts != {_compact(supplier.bank_account)}:
            yield Reason.BANK_ACCOUNT_DIFFERS


def _compact(account: str) -> str:
    return "".join(account.split()).translate(ASCII_UPPERCASE)


def _of_the_amounts(invoice: InvoiceValues) -> Iterator[Reason]:
    above_zero = [invoice.total, *(line.quantity for line in invoice.lines)]
    not_below_zero = [
        invoice.tax,
        *(line.unit_price for line in invoice.lines),
        *(line.amount for line in invoice.lines),
    ]
    if any(value is not None and value <= 0 for value in above_zero) or any(
        value is not None and value < 0 for value in not_below_zero
    ):
        yield Reason.AMOUNT_NOT_POSITIVE
    for line in invoice.lines:
        if (
            line.quantity is not None
            and line.unit_price is not None
            and line.amount is not None
            and abs(line.quantity * line.unit_price - line.amount) > ROUNDING
        ):
            yield Reason.LINE_SUM_WRONG
    if invoice.total is not None and invoice.total >= TOTAL_FOR_A_PERSON:
        yield Reason.TOTAL_TOO_LARGE
    amounts = [line.amount for line in invoice.lines if line.amount is not None]
    if invoice.tax is None or len(amounts) < len(invoice.lines):
        return
    before_tax = sum(amounts, Decimal(0))
    if invoice.tax > 0 and invoice.tax > before_tax * LARGEST_TAX_SHARE:
        yield Reason.TAX_TOO_HIGH
    if invoice.total is not None and before_tax + invoice.tax != invoice.total:
        yield Reason.TOTAL_WRONG


def _match_lines(
    lines: Sequence[InvoiceLine],
    order_lines: Sequence[OrderLine],
) -> tuple[list[Reason], tuple[LineUse, ...]]:
    reasons: list[Reason] = []
    lines_of: defaultdict[OrderLine, list[InvoiceLine]] = defaultdict(list)
    for line in lines:
        if line.description is None:
            continue
        found = _with_description(order_lines, line.description)
        if not found:
            reasons.append(Reason.LINE_NOT_ON_ORDER)
        elif len(found) > 1:
            reasons.append(Reason.LINE_UNCERTAIN)
        else:
            lines_of[found[0]].append(line)
    uses: list[LineUse] = []
    for order_line, together in lines_of.items():
        quantities = [line.quantity for line in together if line.quantity is not None]
        use = LineUse(order_line.id, sum(quantities, Decimal(0)))
        if len(together) > 1:
            reasons.append(Reason.LINE_UNCERTAIN)
        if any(_price_differs(line, order_line) for line in together):
            reasons.append(Reason.PRICE_DIFFERS)
        if use.quantity > order_line.quantity_left:
            reasons.append(Reason.NOT_ENOUGH_LEFT)
        uses.append(use)
    return reasons, tuple(uses)


def _with_description(
    order_lines: Sequence[OrderLine],
    description: str,
) -> list[OrderLine]:
    wanted = words_of(description)
    return [line for line in order_lines if words_of(line.description) == wanted]


def _price_differs(line: InvoiceLine, order_line: OrderLine) -> bool:
    if line.quantity is None or line.amount is None:
        return False
    return abs(line.amount - line.quantity * order_line.unit_price) > ROUNDING

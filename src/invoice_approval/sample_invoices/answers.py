from dataclasses import dataclass
from enum import StrEnum
lazy from datetime import date
lazy from decimal import Decimal


@dataclass(frozen=True)
class Place:
    page: int
    left: float
    bottom: float
    right: float
    top: float


@dataclass(frozen=True)
class Shown[T]:
    value: T
    text: str
    place: Place


@dataclass(frozen=True)
class LineAnswers:
    item: Shown[str]
    description: Shown[str]
    quantity: Shown[int]
    unit_price: Shown[Decimal]
    amount: Shown[Decimal]


@dataclass(frozen=True)
class InvoiceAnswers:
    supplier: Shown[str]
    invoice_number: Shown[str]
    order_number: Shown[str]
    date: Shown[date]
    currency: Shown[str]
    lines: tuple[LineAnswers, ...]
    subtotal: Shown[Decimal]
    tax: Shown[Decimal]
    total: Shown[Decimal]
    bank_account: Shown[str]


@dataclass(frozen=True)
class SampleAnswers:
    file: str
    layout: str
    invoice: InvoiceAnswers


class Outcome(StrEnum):
    GOES_THROUGH = "goes through"
    ONE_INVOICE = "gives one invoice"
    TO_A_PERSON = "goes to a person"


class Reason(StrEnum):
    SAME_FILE = "the same file under another name"
    POSSIBLE_DUPLICATE = "a possible duplicate"
    BANK_ACCOUNT = "a new or changed bank account"
    SEVERAL_ACCOUNTS = "several bank accounts"
    NO_ACCOUNT = "no bank account"
    UNREADABLE_ACCOUNT = "a bank account that cannot be read"
    CONTRADICTION = "values that contradict each other"
    CREDIT_NOTE = "a credit note"
    NO_PURCHASE_ORDER = "no purchase order"
    SEVERAL_INVOICES = "several invoices in one file"
    HIDDEN_TEXT = "hidden text"
    DIFFERENT_TEXT = "text that differs from what the page shows"
    NOT_READABLE = "anything the reader could not handle"


@dataclass(frozen=True)
class SpecialAnswers:
    file: str
    about: str
    outcome: Outcome
    reason: Reason | None
    arrives_after: str | None = None

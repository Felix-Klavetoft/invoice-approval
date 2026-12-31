import re
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Protocol
lazy from datetime import date
lazy from decimal import Decimal

from invoice_approval.confidence import Confidence


@dataclass(frozen=True)
class Place:
    page: int
    left: float
    bottom: float
    right: float
    top: float


@dataclass(frozen=True)
class Source:
    text: str
    place: Place


@dataclass(frozen=True)
class Found[T]:
    value: T
    sources: tuple[Source, ...]
    confidence: Confidence = Confidence.MEDIUM


class WhyMissing(StrEnum):
    NOT_ANSWERED = "not_answered"
    NO_SOURCE = "no_source"
    TWO_READINGS = "two_readings"
    CONTRADICTION = "contradiction"
    DOES_NOT_ADD_UP = "does_not_add_up"


@dataclass(frozen=True)
class Missing:
    missing: WhyMissing
    proposed: str | None = field(default=None, compare=False)


type Value[T] = Found[T] | Missing


@dataclass(frozen=True)
class LineItem:
    description: Value[str]
    quantity: Value[Decimal]
    unit_price: Value[Decimal]
    amount: Value[Decimal]


@dataclass(frozen=True)
class InvoiceReading:
    supplier: Value[str]
    invoice_number: Value[str]
    order_number: Value[str]
    date: Value[date]
    currency: Value[str]
    lines: tuple[LineItem, ...]
    tax: Value[Decimal]
    total: Value[Decimal]


class NextStep(Enum):
    SEND_TO_PERSON = "Send the invoice to a person."
    TRY_AGAIN = "Try again later. Nothing is wrong with the invoice."
    CORRECT_SETTINGS = (
        "Correct the settings and try again. Nothing is wrong with the invoice."
    )


class WhyNotRead(Enum):
    FILE_TOO_LARGE = "The file is too large.", NextStep.SEND_TO_PERSON
    NOT_A_PDF = "The file is not a PDF, or it is broken.", NextStep.SEND_TO_PERSON
    NEEDS_PASSWORD = "The PDF needs a password.", NextStep.SEND_TO_PERSON
    TOO_MANY_PAGES = "The PDF has too many pages.", NextStep.SEND_TO_PERSON
    TOO_MUCH_TEXT = "The PDF has too much text.", NextStep.SEND_TO_PERSON
    TOO_SLOW_TO_OPEN = (
        "It took too long to take the text from the PDF.",
        NextStep.SEND_TO_PERSON,
    )
    TOO_SLOW_TO_DRAW = "It took too long to draw the page.", NextStep.SEND_TO_PERSON
    NOTHING_TO_DRAW = (
        "The file says that the page has no area to show.",
        NextStep.SEND_TO_PERSON,
    )
    TOO_MUCH_MEMORY = (
        "The PDF needs too much memory to open.",
        NextStep.SEND_TO_PERSON,
    )
    STOPPED = (
        "The process that opens the PDF stopped before it was done.",
        NextStep.SEND_TO_PERSON,
    )
    NO_TEXT = "The PDF has no text. It may be a scan.", NextStep.SEND_TO_PERSON
    TOO_LONG_FOR_MODEL = (
        "The invoice has more text than the model can take.",
        NextStep.SEND_TO_PERSON,
    )
    TOO_MANY_LINES = (
        "The invoice has more line items than the model is asked about.",
        NextStep.SEND_TO_PERSON,
    )
    ANSWER_CUT_OFF = (
        "The invoice needs a longer answer than the model may give.",
        NextStep.SEND_TO_PERSON,
    )
    ANSWER_NOT_IN_FORMAT = (
        "The model's answer does not follow the format.",
        NextStep.SEND_TO_PERSON,
    )
    GATEWAY_DOWN = (
        "The gateway does not answer, or its address is wrong.",
        NextStep.TRY_AGAIN,
    )
    GATEWAY_SLOW = "The gateway did not answer in time.", NextStep.TRY_AGAIN
    GATEWAY_FAILED = (
        "The gateway is full, has reached a limit or has a fault.",
        NextStep.TRY_AGAIN,
    )
    GATEWAY_ANSWER_UNKNOWN = (
        "What answers at the gateway's address does not answer like the gateway.",
        NextStep.CORRECT_SETTINGS,
    )
    KEY_REFUSED = "The gateway does not accept the key.", NextStep.CORRECT_SETTINGS
    REQUEST_REFUSED = "The gateway refused the request.", NextStep.CORRECT_SETTINGS
    FOUNDRY_REFUSED_FILE = "Foundry does not accept the file.", NextStep.SEND_TO_PERSON
    FOUNDRY_ANSWER_NOT_IN_FORMAT = (
        "Foundry's answer about the invoice does not follow the documented format.",
        NextStep.SEND_TO_PERSON,
    )
    FOUNDRY_DOWN = (
        "Foundry does not answer, or its address is wrong.",
        NextStep.TRY_AGAIN,
    )
    FOUNDRY_NOT_TRUSTED = (
        "The certificate at Foundry's address is not trusted.",
        NextStep.CORRECT_SETTINGS,
    )
    FOUNDRY_SLOW = "Foundry was not ready in time.", NextStep.TRY_AGAIN
    FOUNDRY_BUSY = "Foundry takes no more calls right now.", NextStep.TRY_AGAIN
    FOUNDRY_FAILED = "Foundry had a fault and gave no result.", NextStep.TRY_AGAIN
    FOUNDRY_ANSWER_UNKNOWN = (
        "What answers at Foundry's address does not answer like Foundry.",
        NextStep.CORRECT_SETTINGS,
    )
    FOUNDRY_KEY_REFUSED = "Foundry does not accept the key.", NextStep.CORRECT_SETTINGS
    FOUNDRY_REQUEST_REFUSED = (
        "Foundry refused the request.",
        NextStep.CORRECT_SETTINGS,
    )

    def __init__(self, message: str, next_step: NextStep) -> None:
        self.message = message
        self.next_step = next_step


class NotReadError(Exception):
    def __init__(self, why: WhyNotRead) -> None:
        super().__init__(f"{why.message} {why.next_step.value}")
        self.why = why


class NotFinishedError(NotReadError):
    pass


class CompaniesError(ValueError):
    pass


@dataclass(frozen=True)
class Companies:
    own_names: tuple[str, ...]
    supplier_names: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.own_names:
            message = "at least one name of your own company is needed"
            raise CompaniesError(message)
        if not all(map(words_in, (*self.own_names, *self.supplier_names))):
            message = "the name of a company needs a letter or a digit"
            raise CompaniesError(message)


def words_in(name: str) -> list[str]:
    return re.findall(r"[^\W_]+", name)


class Reader(Protocol):
    def read(self, pdf: bytes, companies: Companies) -> InvoiceReading: ...

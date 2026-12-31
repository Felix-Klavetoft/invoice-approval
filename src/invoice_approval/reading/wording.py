import re
lazy from collections.abc import Iterator

from invoice_approval.reading.accounts import ACCOUNT
from invoice_approval.reading.printed import find_dates
from invoice_approval.reading.reader import words_in
from invoice_approval.rules import DocumentFault
lazy from invoice_approval.reading.page import Document, Segment

CREDIT = re.compile(r"credit|refund|reversal")
PAYMENT = re.compile(
    r"pay|paid|deposit|advance|balance|instal?lment|settle|receiv|retain|retention"
    r"|outstanding|onaccount",
)
WHEN = r"(?: a date| \d{1,3} days)?"
HARMLESS = re.compile(
    r"(?:or )?(?:please )?(?:pay|payable) (?:in)?to(?: (?:our|the))?(?: bank)?"
    r"(?: account)?(?: (?:no|number))?(?: an account)?"
    rf"|(?:please )?(?:pay|payable) (?:before|by|within){WHEN}"
    rf"|payment due(?: (?:date|before|by|on|within))?{WHEN}"
    rf"|payment terms(?: net)?{WHEN}"
    r"|payment (?:details|instructions|reference)"
    r"|(?:total |amount |total amount )(?:to pay|payable)",
)


def find_faults_in_words(document: Document) -> Iterator[DocumentFault]:
    if any(
        says(CREDIT, "".join(segment.text for segment in row)) for row in document.rows
    ):
        yield DocumentFault.CREDIT_NOTE
    if any(
        says(
            PAYMENT,
            "".join(segment.text for segment in row if not _is_harmless(segment)),
        )
        for row in document.rows
    ):
        yield DocumentFault.PAYMENT_MADE


def says(words: re.Pattern[str], text: str) -> bool:
    return words.search("".join(words_in(text)).casefold()) is not None


def plain_words(text: str) -> str:
    return " ".join(words_in(name_dates_and_accounts(text))).casefold()


def name_dates_and_accounts(text: str) -> str:
    text = ACCOUNT.sub(" an_account ", text)
    for start, end in reversed(find_dates(text)):
        text = f"{text[:start]} a_date {text[end:]}"
    return text


def _is_harmless(segment: Segment) -> bool:
    return HARMLESS.fullmatch(plain_words(segment.text)) is not None

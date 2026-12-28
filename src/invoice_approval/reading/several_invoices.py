import re
from collections import defaultdict
lazy from collections.abc import Callable, Sequence
lazy from decimal import Decimal

from invoice_approval.reading.facts import codes_at
from invoice_approval.reading.labelled import find_labelled
from invoice_approval.reading.labels import TOTALS, Label
from invoice_approval.reading.printed import read_money
from invoice_approval.reading.reader import words_in
from invoice_approval.reading.wording import plain_words, says
lazy from invoice_approval.reading.labelled import Labelled
lazy from invoice_approval.reading.page import Document, Segment

KIND = r"(?:(?:tax|vat|sales) )?"
NUMBER = r"(?:no|nr|num|number|ref|reference|id)"
CODE = r"[^\W\d]*\d\w*"
PAGE = r"(?:page|sheet) \d+(?: of)? \d+"
INVOICE = re.compile(r"invoic")
SHORT_FOR_INVOICE = re.compile(r"\binv\b")
TITLE = re.compile(rf"{KIND}invoice(?: {CODE})*")
TITLE_WITHOUT_A_NUMBER = re.compile(rf"{KIND}invoice")
INVOICE_WITH_A_NUMBER = re.compile(
    rf"\binvoices?(?: {NUMBER})?(?: its number)? {CODE}",
)
HARMLESS_ON_A_LATER_PAGE = re.compile(
    rf"(?:{PAGE} )?{KIND}invoice(?: {NUMBER})? its number"
    rf"(?: continued| {PAGE}|(?: of| dated)? a date)*"
    rf"|{KIND}invoice {NUMBER}"
    r"|invoice (?:date|address)(?: a date)?"
    r"|invoice currency(?: [a-z]{3})?"
    r"|(?:total )?invoice (?:total|amount|value)(?: [a-z]{3})?(?: \d+)*",
)
OWN_NUMBER_AND_WORDS = re.compile(r"its number(?: [^\W\d]+)*")
PAGE_NUMBER = re.compile(
    r"\b(?:page|sheet)\W{0,3}(\d{1,3})\W{0,3}(?:/|of)\W{0,3}(\d{1,3})(?!\d)",
    re.IGNORECASE,
)
WITH_A_SLASH = re.compile(r"\d+ ?/ ?\d+")
PAGE_NUMBER_ALONE = re.compile(r"(\d{1,3}) ?(?:/|of) ?(\d{1,3})", re.IGNORECASE)
NO_AMOUNT: frozenset[Decimal] = frozenset()
LABELS_OF_A_NUMBER = {
    Label.INVOICE_NUMBER,
    Label.ORDER_NUMBER,
    Label.MAYBE_ORDER_NUMBER,
}


def names_itself_an_invoice(document: Document) -> bool:
    return any(map(_is_a_title, document.segments))


def has_several_invoices(document: Document, page_count: int) -> bool:
    labelled = find_labelled(document, ())
    own_number = _find_own_number(labelled)

    def words_of(text: str) -> str:
        text = text.replace("#", " number ")
        if own_number:
            text = own_number.sub(" its_number ", text)
        return SHORT_FOR_INVOICE.sub("invoice", plain_words(text))

    return (
        _has_another_number(labelled, words_of)
        or _has_another_heading(document, words_of)
        or _has_another_total(labelled)
        or _has_a_wrong_page_number(document, labelled, page_count)
    )


def _is_a_title(segment: Segment) -> bool:
    return TITLE.fullmatch(_same_words(segment.text)) is not None


def _same_words(text: str) -> str:
    return " ".join(words_in(text)).casefold()


def _value_of(each: Labelled) -> str:
    return each.values[0].text if each.values else ""


def _is_an_invoice_number(each: Labelled) -> bool:
    return each.label is Label.INVOICE_NUMBER or (
        each.label is Label.UNKNOWN_NUMBER
        and says(INVOICE, each.segment.text)
        and any(map(str.isdigit, _value_of(each)))
    )


def _is_our_reference(each: Labelled) -> bool:
    return each.label is Label.MAYBE_INVOICE_NUMBER and not says(
        INVOICE,
        each.segment.text,
    )


def _has_another_number(
    labelled: Sequence[Labelled],
    words_of: Callable[[str], str],
) -> bool:
    codes = {
        _same_words(code.source.text)
        for label in (Label.INVOICE_NUMBER, Label.MAYBE_INVOICE_NUMBER)
        for code in codes_at(labelled, label)
    }
    if len(codes) > 1:
        return True
    known: set[str] = set()
    for is_of_the_kind in (_is_an_invoice_number, _is_our_reference):
        on_the_first_page = {
            _same_words(_value_of(each))
            for each in labelled
            if each.segment.page == 1 and is_of_the_kind(each)
        }
        if len(on_the_first_page) > 1:
            return True
        known |= on_the_first_page
    return any(
        _same_words(_value_of(each)) not in known
        and not OWN_NUMBER_AND_WORDS.fullmatch(words_of(_value_of(each)))
        for each in labelled
        if each.segment.page > 1
        and (_is_an_invoice_number(each) or _is_our_reference(each))
    )


def _find_own_number(labelled: Sequence[Labelled]) -> re.Pattern[str] | None:
    candidates = [each for each in labelled if each.segment.page == 1 and each.values]
    numbers = [
        *filter(_is_an_invoice_number, candidates),
        *sorted(
            (e for e in candidates if e.label is Label.MAYBE_INVOICE_NUMBER),
            key=lambda each: each.values[0].segment is not each.segment,
        ),
    ]
    for each in numbers:
        text = _value_of(each)
        first_part = text.split()[0]
        if any(map(str.isdigit, first_part)):
            whole, start = (
                r"[\W_]+".join(map(re.escape, words_in(part)))
                for part in (text, first_part)
            )
            return re.compile(
                rf"(?<![^\W_])(?:{whole}|{start})(?![^\W_]|[-/.][^\W_])",
                re.IGNORECASE,
            )
    return None


def _has_another_heading(
    document: Document,
    words_of: Callable[[str], str],
) -> bool:
    first_page = [words_of(each.text) for each in document.segments if each.page == 1]
    later_rows = [row for row in document.rows if row[0].page > 1]
    return (
        len(list(filter(TITLE_WITHOUT_A_NUMBER.fullmatch, first_page))) > 1
        or any(map(INVOICE_WITH_A_NUMBER.search, first_page))
        or any(
            says(
                INVOICE,
                "".join(
                    words
                    for words in [words_of(each.text) for each in row]
                    if not HARMLESS_ON_A_LATER_PAGE.fullmatch(words)
                ),
            )
            for row in later_rows
        )
    )


def _has_another_total(labelled: Sequence[Labelled]) -> bool:
    totals: defaultdict[int, set[frozenset[Decimal]]] = defaultdict(set)
    for each in labelled:
        if each.label in TOTALS:
            amounts = {read_money(value.text) for value in each.values}
            totals[each.segment.page] |= amounts or {NO_AMOUNT}
    pages = list(totals.values())
    return any(page != pages[0] or NO_AMOUNT in page for page in pages[1:])


def _has_a_wrong_page_number(
    document: Document,
    labelled: Sequence[Labelled],
    page_count: int,
) -> bool:
    numbers = {
        value.segment
        for each in labelled
        if each.label in LABELS_OF_A_NUMBER or _is_our_reference(each)
        for value in each.values
    }
    return any(
        (int(found[1]), int(found[2])) != (segment.page, page_count)
        for segment in document.segments
        for found in _find_page_numbers(segment.text)
        if not (segment in numbers and WITH_A_SLASH.fullmatch(segment.text))
    )


def _find_page_numbers(text: str) -> list[re.Match[str]]:
    alone = PAGE_NUMBER_ALONE.fullmatch(text)
    return [alone] if alone else list(PAGE_NUMBER.finditer(text))

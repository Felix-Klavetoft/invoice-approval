import re
from typing import NamedTuple
lazy from collections.abc import Collection, Iterator, Mapping, Sequence

from invoice_approval.reading.labels import AMOUNTS, Label, classify
from invoice_approval.reading.line_items import is_heading
from invoice_approval.reading.printed import (
    CODES,
    HAS_CENTS,
    LOOKS_LIKE_MONEY,
    NUMBER,
    SIGNS,
)
from invoice_approval.reading.values import Printed
lazy from invoice_approval.reading.labelled import Labelled
lazy from invoice_approval.reading.page import Document, Segment

NAMES = {
    r"(?:US|U\.S\.|American) dollars?": "USD",
    r"euros?": "EUR",
    r"(?:pounds? )?sterling|pounds?": "GBP",
    r"dollars?|kron(?:or|er|a|e)|koruna|yen|yuan|renminbi|rupees?|francs?|rand"
    r"|zloty|pesos?|reais|real|dirhams?|riyals?|lira|forint|shekels?|won|baht": None,
}
NOT_A_CURRENCY = re.compile(
    r"all|and|any|are|at|by|cm|cr|dr|due|ea|ex|for|g|gst|h|"
    r"hrs|id|in|is|kg|l|m|ml|mm|net|no|nr|num|of|on|or|our|pay|pc|pcs|"
    r"per|qty|ref|reg|sum|tax|the|to|vat|was|x",
    re.IGNORECASE,
)
SHORT_WORD = r"[^\W\d_]{1,3}"
CENTS = r"\d[\d.,]*[.,]\d\d(?!\d)"
OTHER_DOLLARS = r"(?:A|AU|C|CA|CAN|HK|NT|NZ|R|S|SG)\s\$"
SIGN_OR_CODE = re.compile(
    rf"(?<![^\W\d_])(?:{OTHER_DOLLARS}|[^\W\d_]*\$|[€£¤¥฿₠-⃀]"
    rf"|(?:{'|'.join(CODES)})(?![^\W\d_]))",
)
WORD_BESIDE_AN_AMOUNT = re.compile(
    rf"(?<![^\W\d_])(?P<before>{SHORT_WORD})\.?\s?(?={CENTS})"
    rf"|(?<=[.,]\d\d)\s?(?P<after>{SHORT_WORD})(?![^\W_])",
)
CODE = r"[A-Z]{3}"
CODE_BESIDE_THOUSANDS = re.compile(
    rf"(?<![^\W\d_])(?P<before>{CODE})\s?(?=\d{{1,3}}(?:[.,]\d{{3}})+(?!\d))"
    rf"|(?<=\d[.,]\d{{3}})\s?(?P<after>{CODE})(?![^\W_])",
)
WORD_AND_NUMBER = re.compile(
    rf"(?P<before>{SHORT_WORD})\.?\s?{NUMBER}|{NUMBER}\s?(?P<after>{SHORT_WORD})\.?",
)
AMOUNTS_IN = re.compile(
    rf"\b(?:amounts?|prices?|values?|totals?|sums?|figures)\b[^.\d]*?\bin"
    rf" (?P<word>{SHORT_WORD})\b",
    re.IGNORECASE,
)
ENDS_WITH_A_CODE = re.compile(r"(?P<label>.+?)\W+(?P<word>[A-Z]{3})\W*")
ENDS_WITH_A_WORD = re.compile(rf"(?P<label>.+?)\W+(?P<word>{SHORT_WORD})\W*")
ALL_AMOUNTS = re.compile(
    r"(?:all |the )?(?:amounts?|prices?|sums?|figures) (?:are |is |shown )*in\b.*",
    re.IGNORECASE,
)


class Mention(NamedTuple):
    code: str | None
    start: int
    end: int


def find_currencies(text: str) -> list[Mention]:
    mentions = [
        Mention(name if name in CODES else SIGNS.get(name), *found.span())
        for found in SIGN_OR_CODE.finditer(text)
        for name in [found[0].strip()]
    ]
    taken: set[int] = set()
    for name, code in NAMES.items():
        for found in re.finditer(rf"\b(?:{name})\b", text, re.IGNORECASE):
            if taken.isdisjoint(range(*found.span())):
                taken |= set(range(*found.span()))
                mentions.append(Mention(code, *found.span()))
    words = [
        (found[name], found.span(name))
        for pattern, names in (
            (WORD_BESIDE_AN_AMOUNT, ("before", "after")),
            (CODE_BESIDE_THOUSANDS, ("before", "after")),
            (AMOUNTS_IN, ("word",)),
        )
        for found in pattern.finditer(text)
        for name in names
        if found[name]
    ]
    return [
        *mentions,
        *(Mention(None, *span) for word, span in words if _may_be_a_currency(word)),
    ]


def find_invoice_currencies(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> list[Printed[str]]:
    at_labels = {
        segment
        for each in labelled
        if each.label in {*AMOUNTS, Label.CURRENCY}
        for segment in [each.segment, *(value.segment for value in each.values)]
    }
    amounts = {
        value.segment: value.text
        for each in labelled
        if each.label in AMOUNTS
        for value in each.values
    }
    explained = {
        segment
        for each in labelled
        if each.label not in {*AMOUNTS, Label.CURRENCY}
        for segment in [each.segment, *(value.segment for value in each.values)]
    }
    at_the_label_currency = {
        value.segment
        for each in labelled
        if each.label is Label.CURRENCY
        for value in each.values
    }
    shown: list[Printed[str]] = []
    others: list[Printed[str]] = []
    for segment in document.segments:
        mentions = [
            *find_currencies(segment.text),
            *_words_that_stand_as_one(document, segment),
        ]
        if segment not in explained:
            mentions += _words_beside_a_whole_number(document, segment, amounts)
        if not mentions and segment in at_the_label_currency:
            mentions = [Mention(None, 0, len(segment.text))]
        is_shown = (
            segment.row in table_rows
            or segment in at_labels
            or ALL_AMOUNTS.fullmatch(segment.text)
        )
        (shown if is_shown else others).extend(
            Printed(
                frozenset([each.code] if each.code else []),
                segment.source(each.start, each.end),
                segment.row,
            )
            for each in mentions
        )
    return [*shown, *others] if shown else []


def _words_that_stand_as_one(document: Document, segment: Segment) -> Iterator[Mention]:
    text = segment.text
    if (
        re.fullmatch(rf"{SHORT_WORD}\.?", text)
        and _may_be_a_currency(text.strip("."))
        and any(
            HAS_CENTS.search(other.text) and LOOKS_LIKE_MONEY.fullmatch(other.text)
            for other in _beside(document, segment)
        )
    ):
        yield Mention(None, 0, len(text))
    found = ENDS_WITH_A_CODE.fullmatch(text)
    if any(re.fullmatch(NUMBER, other.text) for other in _beside(document, segment)):
        found = ENDS_WITH_A_WORD.fullmatch(text)
    if (
        found
        and _may_be_a_currency(found["word"])
        and (classify(found["label"]) in AMOUNTS or is_heading(found["label"]))
    ):
        yield Mention(None, *found.span("word"))


def _words_beside_a_whole_number(
    document: Document,
    segment: Segment,
    amounts: Mapping[Segment, str],
) -> Iterator[Mention]:
    text = amounts.get(segment, segment.text)
    found = WORD_AND_NUMBER.fullmatch(text)
    word = (found["before"] or found["after"]) if found else text.strip(".")
    is_beside = found is not None or any(
        re.fullmatch(NUMBER, amounts.get(other, other.text))
        for other in _beside(document, segment)
    )
    is_like_a_code = re.fullmatch(CODE, word) or (
        segment in amounts and re.fullmatch(SHORT_WORD, word)
    )
    if is_beside and is_like_a_code and _may_be_a_currency(word):
        yield Mention(None, 0, len(segment.text))


def _beside(document: Document, segment: Segment) -> list[Segment]:
    row = document.rows[segment.row - 1]
    position = row.index(segment)
    return [*row[max(position - 1, 0) : position], *row[position + 1 : position + 2]]


def _may_be_a_currency(word: str) -> bool:
    return word not in CODES and not NOT_A_CURRENCY.fullmatch(word)

import re
from enum import Enum, auto
from functools import cache
from itertools import islice
from typing import NamedTuple
lazy from collections.abc import Collection

from invoice_approval.reading.labels import PARTIES, Label, classify, read_label
from invoice_approval.reading.reader import Found, words_in
from invoice_approval.reading.values import CONTRADICTION, NO_SOURCE, NOT_ANSWERED
lazy from invoice_approval.reading.model_answer import Copied
lazy from invoice_approval.reading.page import Document, Segment
lazy from invoice_approval.reading.reader import Companies, Value

INDENT_IN_POINTS = 10
TITLE = re.compile(r"\b(?:invoice|credit note)\b", re.IGNORECASE)
END_OF_A_NAME = re.compile(r"\.?\s*(?:$|[,;(])")


class Role(Enum):
    SENDER = auto()
    CUSTOMER = auto()
    OTHER = auto()


class Mention(NamedTuple):
    name: str
    segment: Segment
    start: int
    end: int

    @property
    def stands_alone(self) -> bool:
        text = self.segment.text
        begins_a_word = self.start == 0 or text[self.start - 1].isspace()
        return begins_a_word and END_OF_A_NAME.match(text, self.end) is not None


class LabelsOnThePage:
    def __init__(self, document: Document) -> None:
        self.read = cache(read_label)
        parts = [self.read(each.text) for each in document.segments]
        self.name_a_supplier = any(
            part and part.label is Label.SUPPLIER for part in parts
        )
        others = (
            each for each in document.segments if not self.is_label_or_title(each)
        )
        self.first_two_others = tuple(islice(others, 2))

    def is_label_or_title(self, segment: Segment) -> bool:
        return bool(self.read(segment.text) or TITLE.search(segment.text))


def find_sender(
    companies: Companies,
    document: Document,
    table_rows: Collection[int],
) -> Value[str]:
    mentions = [
        mention
        for segment in document.segments
        for mention in _find_suppliers(companies, segment)
    ]
    names = {mention.name for mention in mentions}
    if len(names) > 1:
        return CONTRADICTION
    labels = LabelsOnThePage(document)
    roles = [
        (_role_of(mention, document, table_rows, labels), mention)
        for mention in mentions
        if mention.stands_alone
    ]
    if any(role is Role.CUSTOMER for role, _ in roles):
        return NO_SOURCE
    for role, mention in roles:
        if role is Role.SENDER:
            source = mention.segment.source(mention.start, mention.end)
            return Found(mention.name, (source,))
    return NO_SOURCE


def find_supplier(copied: Copied | None, sender: Value[str]) -> Value[str]:
    if copied is None:
        return NOT_ANSWERED
    if isinstance(sender, Found) and not _find_name(sender.value, copied.text):
        return NO_SOURCE
    return sender


def _find_suppliers(companies: Companies, segment: Segment) -> list[Mention]:
    own = [
        span for name in companies.own_names for span in _find_name(name, segment.text)
    ]
    mentions = [
        Mention(name, segment, start, end)
        for name in companies.supplier_names
        for start, end in _find_name(name, segment.text)
        if all(end <= own_start or own_end <= start for own_start, own_end in own)
    ]
    return [
        each
        for each in mentions
        if not any(
            other.start <= each.start
            and each.end <= other.end
            and other.end - other.start > each.end - each.start
            for other in mentions
        )
    ]


def _find_name(name: str, text: str) -> list[tuple[int, int]]:
    words = r"[\W_]+".join(map(re.escape, words_in(name)))
    pattern = rf"(?<![^\W_]){words}(?![^\W_])"
    return [found.span() for found in re.finditer(pattern, text, re.IGNORECASE)]


def _role_of(
    mention: Mention,
    document: Document,
    table_rows: Collection[int],
    labels: LabelsOnThePage,
) -> Role:
    segment = mention.segment
    if before := segment.text[: mention.start].strip():
        party = classify(before)
    else:
        party = _party_at(document.left_of(segment), labels) or _party_at(
            _next_above(segment, document),
            labels,
        )
        if party is None and _is_in_the_customers_column(
            segment,
            document,
            table_rows,
            labels,
        ):
            party = Label.CUSTOMER
        if party is None and _is_the_first_name(segment, document, labels):
            party = Label.SUPPLIER
    if party is Label.CUSTOMER:
        return Role.CUSTOMER
    return Role.SENDER if party is Label.SUPPLIER else Role.OTHER


def _party_at(segment: Segment | None, labels: LabelsOnThePage) -> Label | None:
    part = labels.read(segment.text) if segment else None
    if part is None or part.value_start is not None or part.label not in PARTIES:
        return None
    return part.label


def _next_above(segment: Segment, document: Document) -> Segment | None:
    return next(
        (
            other
            for row in reversed(document.rows[: segment.row - 1])
            for other in row
            if other.page == segment.page and other.overlap(segment) > 0
        ),
        None,
    )


def _is_in_the_customers_column(
    segment: Segment,
    document: Document,
    table_rows: Collection[int],
    labels: LabelsOnThePage,
) -> bool:
    for number in range(segment.row - 1, 0, -1):
        row = document.rows[number - 1]
        if number in table_rows or row[0].page != segment.page:
            return False
        next_label = float("inf")
        for other in reversed(row):
            part = labels.read(other.text)
            if part is None:
                continue
            left = other.place.left
            is_under = left - INDENT_IN_POINTS <= segment.place.left < next_label
            if part.label is Label.CUSTOMER and (
                is_under or other.overlap(segment) > 0
            ):
                return True
            next_label = left
    return False


def _is_the_first_name(
    segment: Segment,
    document: Document,
    labels: LabelsOnThePage,
) -> bool:
    if labels.name_a_supplier or any(
        other.row <= segment.row and other != segment
        for other in labels.first_two_others
    ):
        return False
    return all(
        labels.is_label_or_title(each) or re.search(r"\d", each.text)
        for row in document.rows[segment.row : segment.row + 1]
        for each in row
        if document.above(each) == segment
    )

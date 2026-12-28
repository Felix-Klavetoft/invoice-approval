from dataclasses import dataclass, field
from typing import NamedTuple
lazy from collections.abc import Collection

from invoice_approval.reading.labels import (
    AMOUNTS,
    Label,
    LabelledText,
    read_label,
)
from invoice_approval.reading.printed import LOOKS_LIKE_MONEY, PERCENT
lazy from invoice_approval.reading.page import Document, Segment
lazy from invoice_approval.reading.reader import Source


class ValueText(NamedTuple):
    segment: Segment
    start: int

    @property
    def text(self) -> str:
        return self.segment.text[self.start :]

    @property
    def source(self) -> Source:
        return self.segment.source(self.start)


@dataclass
class Labelled:
    label: Label
    segment: Segment
    values: list[ValueText] = field(default_factory=list[ValueText])


def find_labelled(document: Document, table_rows: Collection[int]) -> list[Labelled]:
    found: dict[Segment, Labelled] = {}
    columns: dict[Segment, Labelled] = {}
    for number, row in enumerate(document.rows, 1):
        if number in table_rows:
            continue
        beside: Labelled | None = None
        for segment in row:
            over = document.above(segment)
            column = found.get(over) if over else None
            if over and (column is None or column.values):
                is_money = LOOKS_LIKE_MONEY.fullmatch(segment.text)
                column = columns.get(over) if is_money else None
            part = _read_label(segment, beside, column)
            if part:
                beside = found[segment] = Labelled(part.label, segment)
                if part.value_start is not None:
                    beside.values.append(ValueText(segment, part.value_start))
            elif beside and (not beside.values or beside.label in AMOUNTS):
                beside.values.append(ValueText(segment, 0))
            elif column:
                column.values.append(ValueText(segment, 0))
                if column.label in AMOUNTS:
                    columns[segment] = column
    return list(found.values())


def _read_label(
    segment: Segment,
    beside: Labelled | None,
    column: Labelled | None,
) -> LabelledText | None:
    if beside and PERCENT.fullmatch(segment.text):
        return None
    part = read_label(segment.text)
    waiting = beside if beside and not beside.values else column
    if part and part.value_start and waiting and waiting.label is part.label:
        return None
    return part

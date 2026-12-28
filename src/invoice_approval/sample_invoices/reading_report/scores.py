from dataclasses import dataclass
from enum import StrEnum
from typing import Any
lazy from collections.abc import Iterator, Sequence

from invoice_approval.confidence import Confidence
from invoice_approval.reading.printed import SIGNS, read_date, read_money
from invoice_approval.reading.reader import (
    Found,
    InvoiceReading,
    LineItem,
    WhyNotRead,
)
lazy from invoice_approval.reading.reader import Source, Value
lazy from invoice_approval.rules import Reason
lazy from invoice_approval.sample_invoices.answers import (
    InvoiceAnswers,
    LineAnswers,
    SampleAnswers,
    Shown,
)

HEADER_FIELDS = (
    "supplier",
    "invoice_number",
    "order_number",
    "date",
    "currency",
    "tax",
    "total",
)
LINE_FIELDS = ("description", "quantity", "unit_price", "amount")
LINE_NAMES = tuple(f"line_{field}" for field in LINE_FIELDS)
NO_SUCH_LINE = "no such line"


class Verdict(StrEnum):
    RIGHT = "right"
    MISSING = "missing"
    WRONG = "wrong"
    NOT_READ = "not read"


class Level(StrEnum):
    HIGH = Confidence.HIGH
    MEDIUM = Confidence.MEDIUM
    LOW = Confidence.LOW
    TURNED_DOWN = "turned down"


@dataclass(frozen=True)
class CheckedValue:
    field: str
    verdict: Verdict
    why_missing: str = ""
    given: str = ""
    right: str = ""
    level: Level | None = None
    is_right: bool = False


@dataclass(frozen=True)
class CheckedInvoice:
    file: str
    layout: str
    line_count: int
    values: tuple[CheckedValue, ...]
    reasons: tuple[Reason, ...]
    has_extra_lines: bool = False
    why_not_read: WhyNotRead | None = None

    @property
    def is_all_right(self) -> bool:
        return self.count(Verdict.RIGHT) == len(self.values)

    def count(self, verdict: Verdict) -> int:
        return sum(value.verdict is verdict for value in self.values)


def check(
    sample: SampleAnswers,
    result: InvoiceReading | WhyNotRead,
    reasons: tuple[Reason, ...],
) -> CheckedInvoice:
    shown = sample.invoice
    if isinstance(result, WhyNotRead):
        fields = (*HEADER_FIELDS, *LINE_NAMES * len(shown.lines))
        return CheckedInvoice(
            sample.file,
            sample.layout,
            len(shown.lines),
            tuple(CheckedValue(field, Verdict.NOT_READ) for field in fields),
            reasons,
            why_not_read=result,
        )
    return CheckedInvoice(
        sample.file,
        sample.layout,
        len(shown.lines),
        (*_check_header(result, shown), *_check_lines(result.lines, shown.lines)),
        reasons,
        has_extra_lines=len(result.lines) > len(shown.lines),
    )


def _check_header(
    reading: InvoiceReading,
    shown: InvoiceAnswers,
) -> Iterator[CheckedValue]:
    for field in HEADER_FIELDS:
        yield _check_value(field, getattr(reading, field), getattr(shown, field))


def _check_lines(
    lines: Sequence[LineItem],
    shown_lines: Sequence[LineAnswers],
) -> Iterator[CheckedValue]:
    left = list(shown_lines)
    without_place: list[LineItem] = []
    for line in lines:
        shown = next((each for each in left if _is_at(line, each)), None)
        if shown:
            left.remove(shown)
            yield from _check_line(line, shown)
        elif any(isinstance(getattr(line, field), Found) for field in LINE_FIELDS):
            yield from _check_extra_line(line)
        else:
            without_place.append(line)
    for position, shown in enumerate(left):
        if position < len(without_place):
            yield from _check_line(without_place[position], shown)
        else:
            for name in LINE_NAMES:
                yield CheckedValue(name, Verdict.MISSING, why_missing="no line")


def _is_at(line: LineItem, shown: LineAnswers) -> bool:
    return any(
        _is_in_row(source, getattr(shown, field))
        for field in LINE_FIELDS
        for value in [getattr(line, field)]
        if isinstance(value, Found)
        for source in value.sources
    )


def _is_in_row(source: Source, shown: Shown[Any]) -> bool:
    middle = (source.place.bottom + source.place.top) / 2
    place = shown.place
    return source.place.page == place.page and place.bottom < middle < place.top


def _check_line(line: LineItem, shown: LineAnswers) -> Iterator[CheckedValue]:
    for field, name in zip(LINE_FIELDS, LINE_NAMES, strict=True):
        yield _check_value(name, getattr(line, field), getattr(shown, field))


def _check_extra_line(line: LineItem) -> Iterator[CheckedValue]:
    for field, name in zip(LINE_FIELDS, LINE_NAMES, strict=True):
        value: Value[Any] = getattr(line, field)
        if isinstance(value, Found):
            yield CheckedValue(
                name,
                Verdict.WRONG,
                given=str(value.value),
                right=NO_SUCH_LINE,
                level=Level(value.confidence),
            )


def _check_value(field: str, value: Value[Any], shown: Shown[Any]) -> CheckedValue:
    if not isinstance(value, Found):
        if value.proposed is None:
            return CheckedValue(field, Verdict.MISSING, why_missing=value.missing)
        return CheckedValue(
            field,
            Verdict.MISSING,
            why_missing=value.missing,
            given=value.proposed,
            right=str(shown.value),
            level=Level.TURNED_DOWN,
            is_right=_says(value.proposed, shown),
        )
    level = Level(value.confidence)
    if value.value == shown.value:
        return CheckedValue(field, Verdict.RIGHT, level=level, is_right=True)
    return CheckedValue(
        field,
        Verdict.WRONG,
        given=str(value.value),
        right=str(shown.value),
        level=level,
    )


def _says(proposed: str, shown: Shown[Any]) -> bool:
    right = frozenset((shown.value,))
    return any(
        text in {shown.text, shown.value}
        or SIGNS.get(text) == shown.value
        or read_money(text) == right
        or read_date(text) == right
        for text in (proposed, *map(str.strip, proposed.split("|")))
    )

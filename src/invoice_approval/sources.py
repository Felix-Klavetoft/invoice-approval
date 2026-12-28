import re
from collections import defaultdict
from contextlib import suppress
from operator import eq
from typing import Any, Literal, NamedTuple
lazy from collections.abc import Hashable, Iterable
lazy from uuid import UUID

from psycopg.rows import scalar_row
from pydantic import TypeAdapter, ValidationError
lazy import psycopg

from invoice_approval.reading.printed import read_date
from invoice_approval.reading.reader import Missing, Place, WhyMissing
from invoice_approval.records import Currency, Record, Text
from invoice_approval.rules import (
    SURE_ENOUGH,
    Amount,
    InvoiceLine,
    Reason,
    WrittenDate,
    WrittenValues,
)
lazy from invoice_approval.confidence import Confidence
lazy from invoice_approval.reading.reader import InvoiceReading, Value

HEADER: dict[str, TypeAdapter[Any]] = {
    "supplier": TypeAdapter(Text),
    "invoice_number": TypeAdapter(Text),
    "order_number": TypeAdapter(Text),
    "date": TypeAdapter(WrittenDate),
    "currency": TypeAdapter(Currency),
    "tax": TypeAdapter(Amount),
    "total": TypeAdapter(Amount),
}
CELLS: dict[str, TypeAdapter[Any]] = {
    "description": TypeAdapter(Text),
    "quantity": TypeAdapter(Amount),
    "unit_price": TypeAdapter(Amount),
    "amount": TypeAdapter(Amount),
}
SHOWN_AS_PROPOSED = ("supplier", "invoice_number", "order_number", "date", "currency")
DAY_OF_THE_WEEK = re.compile(
    r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*[.,]? ",
    re.IGNORECASE,
)

UNSURE = {
    "supplier": Reason.SUPPLIER_UNSURE,
    "invoice_number": Reason.INVOICE_NUMBER_UNSURE,
    "order_number": Reason.ORDER_NUMBER_UNSURE,
    "date": Reason.DATE_UNSURE,
    "currency": Reason.CURRENCY_UNSURE,
    "tax": Reason.TAX_UNSURE,
    "total": Reason.TOTAL_UNSURE,
}


class OnThePage(Record):
    places: tuple[Place, ...]
    confidence: Confidence | None = None


class ByAPerson(Record):
    corrected_by: str


class NotFound(Record):
    missing: WhyMissing | Literal["not_usable"]


class TurnedDown(Record):
    missing: WhyMissing
    proposed: Text


type ValueSource = OnThePage | ByAPerson | NotFound | None
type SourceWithProposal = OnThePage | ByAPerson | NotFound | TurnedDown | None


class LineSources(Record):
    description: ValueSource = None
    quantity: ValueSource = None
    unit_price: ValueSource = None
    amount: ValueSource = None


class ValueSources(Record):
    supplier: SourceWithProposal = None
    invoice_number: SourceWithProposal = None
    order_number: SourceWithProposal = None
    date: SourceWithProposal = None
    currency: SourceWithProposal = None
    lines: tuple[LineSources, ...] = ()
    tax: ValueSource = None
    total: ValueSource = None


class SourcedValues(NamedTuple):
    values: WrittenValues
    sources: ValueSources


def take_from(reading: InvoiceReading) -> SourcedValues:
    header = {
        name: _keep(getattr(reading, name), kept_as) for name, kept_as in HEADER.items()
    }
    lines = [
        {name: _keep(getattr(line, name), kept_as) for name, kept_as in CELLS.items()}
        for line in reading.lines
    ]
    header_sources: dict[str, Any] = {
        name: source for name, (_, source) in header.items()
    }
    header_sources.update(_find_proposals(reading))
    return SourcedValues(
        WrittenValues(
            **{name: value for name, (value, _) in header.items()},
            lines=tuple(
                InvoiceLine(**{name: value for name, (value, _) in line.items()})
                for line in lines
            ),
        ),
        ValueSources(
            **header_sources,
            lines=tuple(
                LineSources(**{name: source for name, (_, source) in line.items()})
                for line in lines
            ),
        ),
    )


def _keep(value: Value[Any], kept_as: TypeAdapter[Any]) -> tuple[Any, ValueSource]:
    if isinstance(value, Missing):
        return None, NotFound(missing=value.missing)
    try:
        kept = kept_as.validate_python(value.value)
    except ValidationError:
        return None, NotFound(missing="not_usable")
    places = tuple(source.place for source in value.sources)
    return kept, OnThePage(places=places, confidence=value.confidence)


def _find_proposals(reading: InvoiceReading) -> dict[str, TurnedDown]:
    found: dict[str, TurnedDown] = {}
    for name in SHOWN_AS_PROPOSED:
        value: Value[Any] = getattr(reading, name)
        if not isinstance(value, Missing) or value.proposed is None:
            continue
        proposed = value.proposed.strip()
        if not proposed.isprintable():
            continue
        if name == "date":
            proposed = _plain_date(proposed)
        with suppress(ValidationError):
            found[name] = TurnedDown(missing=value.missing, proposed=proposed)
    return found


def _plain_date(text: str) -> str:
    day_of_the_week = DAY_OF_THE_WEEK.match(text)
    days = read_date(text[day_of_the_week.end() :] if day_of_the_week else text)
    if len(days) != 1:
        return text
    [day] = days
    if day_of_the_week and f"{day:%a}".casefold() != day_of_the_week[1].casefold():
        return text
    return day.isoformat()


def find_unsure(
    values: WrittenValues,
    sources: ValueSources | None,
) -> tuple[Reason, ...]:
    known = sources or ValueSources(lines=(LineSources(),) * len(values.lines))
    of_the_header = [
        reason for name, reason in UNSURE.items() if _is_unsure(name, values, known)
    ]
    is_a_cell_unsure = any(
        _is_unsure(name, line, of_line)
        for line, of_line in zip(values.lines, known.lines, strict=True)
        for name in CELLS
    )
    return (*of_the_header, *([Reason.LINE_VALUE_UNSURE] if is_a_cell_unsure else []))


def _is_unsure(name: str, values: Record, sources: Record) -> bool:
    source: ValueSource = getattr(sources, name)
    if getattr(values, name) is None or isinstance(source, ByAPerson):
        return False
    return not (isinstance(source, OnThePage) and source.confidence in SURE_ENOUGH)


def after_correction(
    before: WrittenValues,
    sources: ValueSources | None,
    after: WrittenValues,
    corrected_by: str,
) -> ValueSources:
    person = ByAPerson(corrected_by=corrected_by)
    known = sources or ValueSources(lines=(LineSources(),) * len(before.lines))
    return ValueSources(
        **_keep_unchanged(HEADER, before, known, after, person),
        lines=_sources_of_lines(before.lines, known.lines, after.lines, person),
    )


def _keep_unchanged(
    names: dict[str, TypeAdapter[Any]],
    before: Record,
    sources: Record,
    after: Record,
    person: ByAPerson,
) -> dict[str, Any]:
    return {
        name: getattr(sources, name)
        if getattr(before, name) == getattr(after, name)
        else person
        for name in names
    }


def _sources_of_lines(
    before: tuple[InvoiceLine, ...],
    sources: tuple[LineSources, ...],
    after: tuple[InvoiceLine, ...],
    person: ByAPerson,
) -> tuple[LineSources, ...]:
    known = tuple(zip(before, sources, strict=True))
    was_at = _find_same_lines(before, after)
    return tuple(
        LineSources(
            **_keep_unchanged(CELLS, *known[was_at[at]], line, person)
            if at in was_at
            else dict.fromkeys(CELLS, person),
        )
        for at, line in enumerate(after)
    )


def _find_same_lines(
    before: tuple[InvoiceLine, ...],
    after: tuple[InvoiceLine, ...],
) -> dict[int, int]:
    if _is_in_place(before, after):
        return {at: at for at in range(len(after))}
    was_at: dict[int, int] = {}
    earlier = _places_of(line.description for line in before)
    for description, places in _places_of(line.description for line in after).items():
        if description is not None and len(places) == len(earlier[description]) == 1:
            was_at[places[0]] = earlier[description][0]
    unchanged = _places_of(map(_cells_of, before))
    for cells, places in _places_of(map(_cells_of, after)).items():
        if len(places) == len(unchanged[cells]):
            was_at |= zip(places, unchanged[cells], strict=True)
    return was_at


def _is_in_place(
    before: tuple[InvoiceLine, ...],
    after: tuple[InvoiceLine, ...],
) -> bool:
    if len(before) != len(after):
        return False
    changed = [
        (_cells_of(old), _cells_of(new))
        for old, new in zip(before, after, strict=True)
        if old != new
    ]
    return all(
        _likeness(old, new) >= max(_likeness(other, new) for other, _ in changed)
        for old, new in changed
    )


class Cells(NamedTuple):
    description: Hashable
    quantity: Hashable
    unit_price: Hashable
    amount: Hashable


def _likeness(old: Cells, new: Cells) -> tuple[bool, int]:
    return old.description == new.description, sum(map(eq, old, new, strict=True))


def _cells_of(line: InvoiceLine) -> Cells:
    return Cells(line.description, line.quantity, line.unit_price, line.amount)


def _places_of[Key: Hashable](keys: Iterable[Key]) -> defaultdict[Key, list[int]]:
    places: defaultdict[Key, list[int]] = defaultdict(list)
    for at, key in enumerate(keys):
        places[key].append(at)
    return places


def save_sources(
    connection: psycopg.Connection,
    invoice_id: UUID,
    sources: ValueSources,
) -> None:
    connection.execute(
        """
        INSERT INTO value_sources (invoice_id, invoice_version, sources)
        SELECT id, version, %s FROM invoices WHERE id = %s
        """,
        [sources.model_dump_json(), invoice_id],
    )


def read_sources(
    connection: psycopg.Connection,
    invoice_id: UUID,
) -> ValueSources | None:
    sources = (
        connection.cursor(row_factory=scalar_row)
        .execute(
            """
            SELECT sources FROM value_sources WHERE invoice_id = %s
            ORDER BY invoice_version DESC LIMIT 1
            """,
            [invoice_id],
        )
        .fetchone()
    )
    return None if sources is None else ValueSources.model_validate(sources)

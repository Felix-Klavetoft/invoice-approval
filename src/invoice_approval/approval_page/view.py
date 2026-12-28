from typing import NamedTuple
lazy from collections.abc import Iterator

lazy from pydantic import BaseModel

from invoice_approval.approval_page import words
from invoice_approval.approval_page.answers import (
    CELLS,
    HEADER,
    LineSources,
    Sources,
    Values,
)
lazy from invoice_approval.approval_page.answers import Invoice, Page, Place, Source

AMOUNTS = frozenset({"tax", "total", "quantity", "unit_price", "amount"})
ROOM_AROUND_A_VALUE = 2


class Value(NamedTuple):
    key: str
    label: str
    text: str | None
    note: str
    is_unsure: bool
    places: tuple[Place, ...]
    proposed: str | None

    @property
    def page(self) -> int | None:
        return self.places[0].page if self.places else None


class ShownValues(NamedTuple):
    header: tuple[Value, ...]
    lines: tuple[tuple[Value, ...], ...]

    def all(self) -> Iterator[Value]:
        yield from self.header
        for line in self.lines:
            yield from line


class Box(NamedTuple):
    x: float
    y: float
    width: float
    height: float


class Mark(NamedTuple):
    key: str
    label: str
    boxes: tuple[Box, ...]


class PageShown(NamedTuple):
    number: int
    page_count: int
    image: str
    width: float
    height: float
    marks: tuple[Mark, ...]


def shown_values(invoice: Invoice) -> ShownValues:
    values = invoice.values or Values()
    sources = invoice.sources or Sources()
    of_lines = sources.lines or (LineSources(),) * len(values.lines)
    return ShownValues(
        tuple(_values(HEADER, "", "", values, sources)),
        tuple(
            tuple(_values(CELLS, f"line-{at}-", f"Line {at}, ", line, of_line))
            for at, (line, of_line) in enumerate(
                zip(values.lines, of_lines, strict=True),
                start=1,
            )
        ),
    )


def _values(
    names: dict[str, str],
    prefix: str,
    before_label: str,
    values: BaseModel,
    sources: BaseModel,
) -> Iterator[Value]:
    for name, label in names.items():
        written: str | None = getattr(values, name)
        source: Source | None = getattr(sources, name)
        yield Value(
            key=f"{prefix}{name}",
            label=f"{before_label}{label}",
            text=words.amount(written) if written and name in AMOUNTS else written,
            note=_note(written, source),
            is_unsure=source is not None and source.confidence == "low",
            places=source.places if source else (),
            proposed=source.proposed if source else None,
        )


def _note(written: str | None, source: Source | None) -> str:
    if source is None:
        return "Not read" if written is None else "Its place is not known"
    if source.corrected_by is not None:
        done = "Left out by" if written is None else "Corrected by"
        return f"{done} {words.person(source.corrected_by)}"
    if source.missing is not None:
        return words.why_missing(source.missing)
    sure = f"{source.confidence} confidence" if source.confidence else ""
    page = f"Page {source.places[0].page}" if source.places else ""
    return ", ".join(filter(None, (page, sure)))


def page_with_marks(page: Page, values: ShownValues | None) -> PageShown:
    marks = () if values is None or page.rotation else tuple(_marks(page, values))
    return PageShown(
        page.number,
        page.page_count,
        page.image,
        page.width,
        page.height,
        marks,
    )


def _marks(page: Page, values: ShownValues) -> Iterator[Mark]:
    for value in values.all():
        boxes = tuple(
            _box(page, place) for place in value.places if place.page == page.number
        )
        if boxes:
            yield Mark(value.key, value.label, boxes)


def _box(page: Page, place: Place) -> Box:
    room = ROOM_AROUND_A_VALUE
    return Box(
        x=round(place.left - page.left - room, 2),
        y=round(page.bottom + page.height - place.top - room, 2),
        width=round(place.right - place.left + 2 * room, 2),
        height=round(place.top - place.bottom + 2 * room, 2),
    )

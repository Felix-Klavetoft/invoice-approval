import re
from dataclasses import dataclass, replace
from typing import Any
lazy from collections.abc import Collection, Iterator, Mapping

from invoice_approval.reading.foundry_answer import find
from invoice_approval.reading.header import read_printed
from invoice_approval.reading.local_reader import compare
from invoice_approval.reading.model_answer import Copied, ModelAnswer, PlacedItem
from invoice_approval.reading.page import Segment, lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.printed import read_date, read_money
from invoice_approval.reading.rating import lower
from invoice_approval.reading.reader import Found, NotReadError, Place, WhyNotRead
from invoice_approval.reading.sums import ProvenSums
lazy from invoice_approval.reading.foundry_answer import AnsweredField, AnsweredInvoice
lazy from invoice_approval.reading.foundry_service import FoundryService
lazy from invoice_approval.reading.page import Document
lazy from invoice_approval.reading.pdf_text import Letter
lazy from invoice_approval.reading.reader import (
    Companies,
    InvoiceReading,
    LineItem,
    Value,
)
lazy from invoice_approval.reading.sums import Sums

type Fields = Mapping[str, AnsweredField]

LEAST_CONFIDENCE = 0.3
POINTS_PER_INCH = 72
FOUR_CORNERS = re.compile(r"D\((\d{1,4})((?:,\d+(?:\.\d+)?){8})\)", re.ASCII)
HEADER = {
    "supplier": ("VendorName",),
    "invoice_number": ("InvoiceId",),
    "order_number": ("PONumber",),
    "date": ("InvoiceDate",),
    "currency": ("TotalAmount", "CurrencyCode"),
    "tax": ("TotalTaxAmount", "Amount"),
    "total": ("TotalAmount", "Amount"),
}
CELLS = {
    "description": ("Description",),
    "quantity": ("Quantity",),
    "unit_price": ("UnitPrice", "Amount"),
    "amount": ("TotalAmount", "Amount"),
}
NOTHING_COPIED = Copied(text="", row=1)


class FoundryReader:
    def __init__(self, service: FoundryService) -> None:
        self._service = service

    def read(self, pdf: bytes, companies: Companies) -> InvoiceReading:
        document = lay_out(read_letters(pdf))
        if not document.rows:
            raise NotReadError(WhyNotRead.NO_TEXT)
        invoice = self._service.analyze(pdf)
        printed = read_printed(document, companies)
        pages = AnsweredPages.of(invoice, document)
        reading = compare(_to_answer(invoice.fields, pages, printed.sums), printed)
        return _lower_where_unsure(reading, invoice.fields, pages)


@dataclass(frozen=True)
class AnsweredPages:
    document: Document
    heights: Mapping[int, float]

    @classmethod
    def of(cls, invoice: AnsweredInvoice, document: Document) -> AnsweredPages:
        return cls(document, {page.number: page.height for page in invoice.pages})

    def copy(self, field: AnsweredField) -> Copied | None:
        given = _value_of(field)
        if given is None:
            return None
        parts = [
            Segment(letters, segment.page, segment.row)
            for place in self.places_of(field)
            for segment in self.document.segments
            if (letters := _letters_inside(place, segment))
        ]
        text = " ".join(" ".join(part.text for part in parts).split())
        if given not in _readings_of(text, field):
            return NOTHING_COPIED
        return Copied(text=text, row=parts[0].row)

    def places_of(self, field: AnsweredField) -> list[Place]:
        places: list[Place] = []
        for part in (field.source or "").split(";"):
            corners = FOUR_CORNERS.fullmatch(part)
            height = self.heights.get(int(corners[1])) if corners else None
            if corners is None or height is None:
                return []
            numbers = [float(number) for number in corners[2].split(",")[1:]]
            across, down = numbers[::2], numbers[1::2]
            places.append(
                Place(
                    int(corners[1]),
                    min(across) * POINTS_PER_INCH,
                    (height - max(down)) * POINTS_PER_INCH,
                    max(across) * POINTS_PER_INCH,
                    (height - min(down)) * POINTS_PER_INCH,
                ),
            )
        return places


def _value_of(field: AnsweredField) -> object:
    if field.text is not None:
        return " ".join(field.text.split()) or None
    return field.day if field.number is None else field.number


def _readings_of(text: str, field: AnsweredField) -> Collection[object]:
    if field.text is not None:
        return {text}
    return read_date(text) if field.number is None else read_money(text)


def _letters_inside(place: Place, segment: Segment) -> tuple[Letter, ...]:
    if segment.page != place.page:
        return ()
    return tuple(
        letter for letter in segment.letters if _is_middle_inside(letter, place)
    )


def _share_a_middle(one: Place, other: Place) -> bool:
    return one.page == other.page and (
        _is_middle_inside(one, other) or _is_middle_inside(other, one)
    )


def _is_middle_inside(shape: Letter | Place, place: Place) -> bool:
    return (
        place.left <= (shape.left + shape.right) / 2 <= place.right
        and place.bottom <= (shape.bottom + shape.top) / 2 <= place.top
    )


def _to_answer(fields: Fields, pages: AnsweredPages, sums: Sums) -> ModelAnswer:
    total = pages.copy(find(fields, *HEADER["total"]))
    return ModelAnswer(
        supplier=pages.copy(find(fields, *HEADER["supplier"])),
        invoice_number=pages.copy(find(fields, *HEADER["invoice_number"])),
        order_number=pages.copy(find(fields, *HEADER["order_number"])),
        invoice_date=pages.copy(find(fields, *HEADER["date"])),
        currency=_copy_currency(fields, total),
        items=tuple(
            _copy_item(item.parts, pages) for item in find(fields, "LineItems").entries
        ),
        taxes=_copy_taxes(fields, pages, sums),
        total=total,
    )


def _copy_currency(fields: Fields, total: Copied | None) -> Copied | None:
    if find(fields, *HEADER["currency"]).text is None:
        return None
    codes = set(_currency_codes(fields))
    if len(codes) > 1:
        return NOTHING_COPIED
    return Copied(text=codes.pop(), row=(total or NOTHING_COPIED).row)


def _currency_codes(fields: Fields) -> Iterator[str]:
    for name, field in fields.items():
        if name == "CurrencyCode" and field.text is not None:
            yield field.text
        yield from _currency_codes(field.parts)
        for entry in field.entries:
            yield from _currency_codes(entry.parts)


def _copy_taxes(fields: Fields, pages: AnsweredPages, sums: Sums) -> tuple[Copied, ...]:
    whole = find(fields, *HEADER["tax"]).number
    if whole is None:
        return ()
    if not isinstance(sums, ProvenSums) or whole != sums.tax:
        return (NOTHING_COPIED,)
    details = find(fields, "TaxDetails").entries
    if not details:
        return tuple(
            Copied(text=each.source.text, row=each.row) for each in sums.tax_rows
        )
    amounts = [find(detail.parts, "Amount", "Amount") for detail in details]
    if sum(amount.number or 0 for amount in amounts) != whole:
        return (NOTHING_COPIED,)
    return tuple(pages.copy(amount) or NOTHING_COPIED for amount in amounts)


def _copy_item(item: Fields, pages: AnsweredPages) -> PlacedItem:
    cells = {
        cell: pages.copy(find(item, *names)) or NOTHING_COPIED
        for cell, names in CELLS.items()
    }
    return PlacedItem(
        row=max(copied.row for copied in cells.values()),
        rows_of_right_cells=frozenset(
            copied.row for copied in cells.values() if copied != NOTHING_COPIED
        ),
        **{cell: copied.text for cell, copied in cells.items()},
    )


def _lower_where_unsure(
    reading: InvoiceReading,
    fields: Fields,
    pages: AnsweredPages,
) -> InvoiceReading:
    items = find(fields, "LineItems").entries
    cells = {
        cell: [
            (place, field)
            for item in items
            for field in [find(item.parts, *names)]
            for place in pages.places_of(field)
        ]
        for cell, names in CELLS.items()
    }

    def in_cell(line: LineItem, cell: str) -> Value[Any]:
        value: Value[Any] = getattr(line, cell)
        is_unsure = isinstance(value, Found) and any(
            _is_unsure(field) and _share_a_middle(source.place, place)
            for place, field in cells[cell]
            for source in value.sources
        )
        return lower(value) if is_unsure else value

    return replace(
        reading,
        lines=tuple(
            replace(line, **{cell: in_cell(line, cell) for cell in CELLS})
            for line in reading.lines
        ),
        **{
            name: _lower_if_unsure(getattr(reading, name), find(fields, *names))
            for name, names in HEADER.items()
        },
    )


def _lower_if_unsure(value: Value[Any], field: AnsweredField) -> Value[Any]:
    return lower(value) if _is_unsure(field) else value


def _is_unsure(field: AnsweredField) -> bool:
    return field.confidence is not None and field.confidence < LEAST_CONFIDENCE

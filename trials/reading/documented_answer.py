import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Self

from pydantic import BaseModel, Field

from trials.reading.extract import drawn_rows
from trials.reading.invoices import INVOICES
from trials.reading.page import (
    Place,
    Row,
    Segment,
    find_currency,
    find_tax,
    into_rows,
    read_amount,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

SOURCE = re.compile(r"D\((\d+),([\d.,]+)\)")
LETTERS = re.compile(r"[a-z]", re.IGNORECASE)


class Span(BaseModel):
    offset: int
    length: int


class ReadField(BaseModel):
    type: str
    text: str | None = Field(None, alias="valueString")
    day: date | None = Field(None, alias="valueDate")
    number: Decimal | None = Field(None, alias="valueNumber")
    parts: dict[str, ReadField] = Field({}, alias="valueObject")
    entries: list[ReadField] = Field([], alias="valueArray")
    spans: list[Span] = []
    confidence: float | None = None
    source: str | None = None

    @property
    def value(self) -> str | date | Decimal | None:
        return next(
            (
                each
                for each in (self.text, self.day, self.number)
                if each is not None
            ),
            None,
        )


class Line(BaseModel):
    content: str
    source: str


class Page(BaseModel):
    lines: list[Line]


class Content(BaseModel):
    markdown: str
    fields: dict[str, ReadField]
    pages: list[Page]


class Result(BaseModel):
    analyzer: str = Field(alias="analyzerId")
    api_version: str = Field(alias="apiVersion")
    created_at: str = Field(alias="createdAt")
    contents: list[Content]


class RecordedAnswer(BaseModel):
    result: Result


class Box(NamedTuple):
    page: int
    left: float
    top: float
    right: float
    bottom: float

    @classmethod
    def read(cls, source: str) -> Self:
        [page, numbers] = SOURCE.findall(source)[0]
        points = [float(number) for number in numbers.split(",")]
        across, down = points[::2], points[1::2]
        return cls(int(page), min(across), min(down), max(across), max(down))


class Needed(NamedTuple):
    name: str
    path: list[str]
    label: str


HEADER = [
    Needed("supplier", ["VendorName"], r"^(supplier|vendor|seller|from)\b"),
    Needed("invoice number", ["InvoiceId"], r"^invoice\b"),
    Needed("order number", ["PONumber"], r"^(p\.?o\.?|order)\b"),
    Needed("invoice date", ["InvoiceDate"], r"^invoice date"),
    Needed("currency", ["TotalAmount", "CurrencyCode"], ""),
    Needed("total tax", ["TotalTaxAmount", "Amount"], r"\btax\b"),
    Needed("total", ["TotalAmount", "Amount"], r"^total"),
]
ITEM = [
    Needed("description", ["Description"], r"^description"),
    Needed("quantity", ["Quantity"], r"^(qty|quantity)"),
    Needed("unit price", ["UnitPrice", "Amount"], r"price"),
    Needed("amount", ["TotalAmount", "Amount"], r"amount"),
]


PLANTED: list[tuple[str, str, list[str], dict[str, object]]] = [
    ("invoice number", "the customer's id", ["CustomerId"], {}),
    ("invoice date", "the due date", ["DueDate"], {}),
    ("currency", "EUR", ["TotalAmount", "CurrencyCode"], {"text": "EUR"}),
    (
        "total tax",
        "12.00",
        ["TotalTaxAmount", "Amount"],
        {"number": Decimal("12.00")},
    ),
    ("total", "the amount due", ["AmountDue", "Amount"], {}),
    ("total", "the subtotal", ["SubtotalAmount", "Amount"], {}),
    ("total", "1100", ["TotalAmount", "Amount"], {"number": Decimal(1100)}),
]


def follow(parts: dict[str, ReadField], path: list[str]) -> ReadField | None:
    field = None
    for step in path:
        field = parts.get(step)
        parts = field.parts if field else {}
    return field


def is_header(row: Row) -> bool:
    return not any(letter.isdigit() for segment in row for letter in segment.text)


def nearest_label(box: Box, rows: list[Row]) -> str:
    height = (box.top + box.bottom) / 2
    middle = (box.left + box.right) / 2
    [number, holder] = next(
        (number, segment)
        for number, row in enumerate(rows)
        for segment in row
        if segment.left <= middle <= segment.right
        and segment.top <= height <= segment.bottom
    )
    before = [
        segment.text
        for segment in rows[number]
        if segment.right <= holder.left and LETTERS.search(segment.text)
    ]
    above = [
        segment.text
        for row in reversed(rows[:number])
        for segment in row
        if is_header(row) and segment.left < box.right and segment.right > box.left
    ]
    inside = holder.text.partition(":")[0] if ":" in holder.text else ""
    return " / ".join(filter(None, [inside, *before[-1:], *above[:1]]))


def same_as_printed(field: ReadField, printed: str) -> bool:
    match field.value:
        case Decimal() as number:
            amount = read_amount(printed)
            return (amount if amount is not None else Decimal(printed)) == number
        case date() as day:
            month, day_number, year = printed.split("/")
            return day == date(int(year), int(month), int(day_number))
        case text:
            return text == printed


def shown(places: list[Place]) -> str:
    return ", ".join(f"row {place.row} {place.text!r}" for place in places) or "none"


def own_places(needed: Needed, field: ReadField, rows: list[Row]) -> list[Place]:
    if needed.name == "currency" and field.text:
        return find_currency(field.text, rows)
    if needed.name == "total tax" and field.number is not None:
        return find_tax(field.number, rows)
    return []


def check(
    needed: Needed,
    field: ReadField | None,
    content: Content,
    rows: list[Row],
) -> tuple[bool, str]:
    if field is None or field.value is None:
        return False, "no value"
    if field.source is None:
        places = own_places(needed, field, rows)
        return bool(places), f"no source, no confidence, core finds {shown(places)}"
    [span] = field.spans
    printed = content.markdown[span.offset : span.offset + span.length]
    box = Box.read(field.source)
    label = nearest_label(box, rows)
    has_label = any(
        re.search(needed.label, part, re.IGNORECASE) for part in label.split(" / ")
    )
    passes = same_as_printed(field, printed) and has_label
    return passes, (
        f"source on page {box.page}, printed {printed!r}, label {label!r}, "
        f"confidence {field.confidence}"
    )


def every_field(name: str, field: ReadField) -> Iterator[tuple[str, ReadField]]:
    if not field.parts and not field.entries and field.type not in {"object", "array"}:
        yield name, field
    for part, inner in field.parts.items():
        yield from every_field(f"{name}.{part}", inner)
    for inner in field.entries:
        yield from every_field(f"{name}.*", inner)


def names(
    fields: list[tuple[str, ReadField]],
    belongs: Callable[[ReadField], bool],
) -> str:
    return ", ".join(sorted({name for name, field in fields if belongs(field)}))


def report(answer: RecordedAnswer) -> Iterator[str]:
    result = answer.result
    [content] = result.contents
    [page] = content.pages
    rows = into_rows(
        Segment(line.content, *Box.read(line.source)[1:]) for line in page.lines
    )
    yield f"{result.analyzer}, API {result.api_version}, answered {result.created_at}"
    fields = [
        found
        for name, field in content.fields.items()
        for found in every_field(name, field)
    ]
    yield f"a value with a source and a confidence: {
        names(fields, lambda each: each.value is not None and each.source is not None)
    }"
    yield f"a value with neither: {
        names(
            fields,
            lambda each: (
                each.value is not None
                and each.source is None
                and each.confidence is None
            ),
        )
    }"
    yield f"a confidence and no value: {
        names(fields, lambda each: each.value is None and each.confidence is not None)
    }"
    yield ""
    needed = [(each.name, each, follow(content.fields, each.path)) for each in HEADER]
    needed += [
        (f"line {number} {each.name}", each, follow(item.parts, each.path))
        for number, item in enumerate(content.fields["LineItems"].entries, 1)
        for each in ITEM
    ]
    passed: list[bool] = []
    for name, each, field in needed:
        passes, why = check(each, field, content, rows)
        passed.append(passes)
        yield f"{'passes' if passes else 'STOPS':<7}{name}: {why}"
    yield f"required values that pass the source rule: {sum(passed)} of {len(passed)}"
    yield ""
    yield "the same answer with one wrong value at a time"
    by_name = {each.name: each for each in HEADER}
    for name, wrong, path, change in PLANTED:
        field = follow(content.fields, path)
        planted = field.model_copy(update=change) if field else None
        passes, why = check(by_name[name], planted, content, rows)
        yield f"{'PASSES' if passes else 'stops':<7}{name} is {wrong}: {why}"
    yield ""
    yield "the core's own search in the ten sample invoices, given only the value"
    for name, invoice in INVOICES.items():
        own = drawn_rows(invoice)
        currency = find_currency(invoice.currency, own)
        tax = find_tax(invoice.tax, own)
        yield f"  {name}: {invoice.currency} in {shown(currency)}"
        yield f"  {name}: tax {invoice.tax} in {shown(tax)}"


def main() -> None:
    answer = RecordedAnswer.model_validate_json(Path(sys.argv[1]).read_bytes())
    sys.stdout.write("\n".join(report(answer)) + "\n")


if __name__ == "__main__":
    main()

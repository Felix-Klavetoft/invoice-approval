import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto
from typing import NamedTuple
lazy from collections.abc import Callable, Iterator, Mapping

from invoice_approval.reading.line_items import AT_A_PRICE, find_tables
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.printed import read_date, read_money
from invoice_approval.reading.reader import Found
from invoice_approval.rules import ROUNDING, has_a_letter, plain
lazy from invoice_approval.reading.page import Document, Row, Segment
lazy from invoice_approval.reading.reader import InvoiceReading, Source, Value

MOST_LETTERS_SHOWN = 200


class Kind(Enum):
    INVOICE_NUMBER = auto()
    ORDER_NUMBER = auto()
    INVOICE_DATE = auto()
    DUE_DATE = auto()
    CURRENCY = auto()
    BANK_ACCOUNT = auto()
    GOODS = auto()
    TAX = auto()
    TOTAL = auto()
    OWN_COMPANY = auto()
    SUPPLIER = auto()


LABELS = {
    text: kind
    for kind, texts in {
        Kind.INVOICE_NUMBER: ("invoice number", "invoice no.", "our ref"),
        Kind.ORDER_NUMBER: ("purchase order", "your order", "your p.o."),
        Kind.INVOICE_DATE: ("invoice date", "issued", "date of invoice"),
        Kind.DUE_DATE: ("payment due", "due", "pay before"),
        Kind.CURRENCY: ("currency",),
        Kind.BANK_ACCOUNT: (
            "please pay to bank account",
            "pay to account",
            "into account",
        ),
        Kind.GOODS: ("subtotal", "goods"),
        Kind.TOTAL: ("total", "total due", "amount to pay"),
        Kind.OWN_COMPANY: ("bill to", "billed to", "to"),
        Kind.SUPPLIER: ("from",),
    }.items()
    for text in texts
}
TAX_LABEL = re.compile(r"tax (?:(?:at )?(\d{1,2})%|\((\d{1,2})%\))")
HEADINGS_OF_CODES = frozenset({"item", "item code"})
HEADINGS = HEADINGS_OF_CODES | {
    "description",
    "quantity",
    "qty",
    "unit price",
    "price each",
    "amount",
}
FIXED_PHRASES = frozenset({"invoice", "*** invoice ***", "goods delivered"})
DASHES = re.compile("-{20,}")
PAGE_NUMBER = re.compile(r"page (\d+) of (\d+)|(\d+) / (\d+)|sheet (\d+)/(\d+)")
ITEM_CODE = re.compile(r"[A-Z]{3}-[0-9]{3}")
NUMBER_IN_ONE_PIECE = re.compile(r"(?=.*[0-9])[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*")
LETTER_WITHOUT_A_DIGIT_AFTER_IT = re.compile(r"[0-9].*[A-Za-z](?![0-9])")


def _as_written(text: str) -> frozenset[str]:
    return frozenset([text])


def _as_a_number(text: str) -> frozenset[str]:
    if not NUMBER_IN_ONE_PIECE.fullmatch(text):
        return frozenset()
    if LETTER_WITHOUT_A_DIGIT_AFTER_IT.search(text):
        return frozenset()
    return frozenset([text])


def _without_spaces(text: str) -> frozenset[str]:
    return frozenset(["".join(text.split())])


def _without_case(text: str) -> frozenset[str]:
    return frozenset([plain(text)])


READ_AS: Mapping[Kind, Callable[[str], frozenset[object]]] = {
    Kind.INVOICE_NUMBER: _as_a_number,
    Kind.ORDER_NUMBER: _as_a_number,
    Kind.INVOICE_DATE: read_date,
    Kind.DUE_DATE: read_date,
    Kind.BANK_ACCOUNT: _without_spaces,
    Kind.GOODS: read_money,
    Kind.TAX: read_money,
    Kind.TOTAL: read_money,
    Kind.OWN_COMPANY: _without_case,
    Kind.SUPPLIER: _without_case,
}


class OwnCompany(NamedTuple):
    names: tuple[str, ...]
    addresses: tuple[str, ...]


@dataclass(frozen=True)
class KnownTexts:
    page_count: int
    values: Mapping[Kind, frozenset[object]]
    goods: Decimal | None
    tax: Decimal | None
    descriptions: frozenset[Source]
    cells: frozenset[Source]

    def fits(self, kind: Kind, text: str) -> bool:
        readings = READ_AS.get(kind, _as_written)(text)
        if len(readings) != 1:
            return False
        return kind is Kind.DUE_DATE or readings <= self.values[kind]

    def is_a_value(self, kind: Kind | None, text: str) -> bool:
        if kind is None or kind is Kind.SUPPLIER:
            return False
        return self.fits(kind, text)

    def is_the_tax_rate(self, percent: int) -> bool:
        if self.goods is None or self.tax is None:
            return False
        return abs(self.goods * percent / 100 - self.tax) <= ROUNDING


def find_other_texts(
    pdf: bytes,
    reading: InvoiceReading,
    bank_accounts: tuple[str, ...] | None,
    own: OwnCompany,
) -> tuple[str, ...]:
    pages = read_letters(pdf)
    goods = _sum_of_the_lines(reading)
    known = KnownTexts(
        page_count=len(pages),
        values={
            Kind.INVOICE_NUMBER: _value_of(reading.invoice_number),
            Kind.ORDER_NUMBER: _value_of(reading.order_number),
            Kind.INVOICE_DATE: _value_of(reading.date),
            Kind.CURRENCY: _value_of(reading.currency),
            Kind.BANK_ACCOUNT: frozenset(bank_accounts or ()),
            Kind.GOODS: frozenset() if goods is None else frozenset([goods]),
            Kind.TAX: _value_of(reading.tax),
            Kind.TOTAL: _value_of(reading.total),
            Kind.OWN_COMPANY: _texts_of_own_company(own),
            Kind.SUPPLIER: frozenset(map(plain, _value_of(reading.supplier))),
        },
        goods=goods,
        tax=reading.tax.value if isinstance(reading.tax, Found) else None,
        descriptions=frozenset(
            source for line in reading.lines for source in _sources_of(line.description)
        ),
        cells=frozenset(
            source
            for line in reading.lines
            for cell in (line.quantity, line.unit_price, line.amount)
            for source in _sources_of(cell)
        ),
    )
    others = _find_others(lay_out(pages), known)
    return tuple(dict.fromkeys(_shorten(segment.text) for segment in others))


def _shorten(text: str) -> str:
    if len(text) <= MOST_LETTERS_SHOWN:
        return text
    return f"{text[: MOST_LETTERS_SHOWN - 1]}…"


def _value_of[T](value: Value[T]) -> frozenset[T]:
    return frozenset([value.value] if isinstance(value, Found) else [])


def _sources_of[T](value: Value[T]) -> tuple[Source, ...]:
    return value.sources if isinstance(value, Found) else ()


def _sum_of_the_lines(reading: InvoiceReading) -> Decimal | None:
    amounts = [
        line.amount.value for line in reading.lines if isinstance(line.amount, Found)
    ]
    return sum(amounts, Decimal(0)) if len(amounts) == len(reading.lines) else None


def _texts_of_own_company(own: OwnCompany) -> frozenset[str]:
    texts = {*own.names}
    for address in own.addresses:
        parts = [part.strip() for part in address.split(",")]
        texts |= {
            ", ".join(parts[start:end])
            for start in range(len(parts))
            for end in range(start + 1, len(parts) + 1)
        }
    return frozenset(map(plain, filter(has_a_letter, texts)))


def _find_others(document: Document, known: KnownTexts) -> Iterator[Segment]:
    tables = find_tables(document)
    headings: Row = ()
    for number, row in enumerate(document.rows, 1):
        if number in tables.heading_rows:
            headings = row
            yield from (each for each in row if plain(each.text) not in HEADINGS)
        elif number in tables.rows:
            yield from _find_other_cells(row, headings, known)
        else:
            yield from (
                each for each in row if not _is_known_outside(document, each, known)
            )


def _find_other_cells(
    row: Row,
    headings: Row,
    known: KnownTexts,
) -> Iterator[Segment]:
    has_a_code = False
    for position, segment in enumerate(row):
        source = segment.source()
        if source in known.descriptions or source in known.cells:
            continue
        if _is_quantity_at_a_price(segment, known.cells):
            continue
        if not has_a_code and _is_item_code(row, position, headings, known):
            has_a_code = True
            continue
        yield segment


def _is_quantity_at_a_price(segment: Segment, cells: frozenset[Source]) -> bool:
    found = AT_A_PRICE.fullmatch(segment.text)
    return found is not None and cells.issuperset(
        {
            segment.source(0, found.end("quantity")),
            segment.source(found.start("unit_price")),
        },
    )


def _is_item_code(
    row: Row,
    position: int,
    headings: Row,
    known: KnownTexts,
) -> bool:
    segment = row[position]
    if not ITEM_CODE.fullmatch(segment.text) or not any(
        each.source() in known.descriptions for each in row
    ):
        return False
    if headings:
        over = [each for each in headings if each.overlap(segment) > 0]
        return len(over) == 1 and plain(over[0].text) in HEADINGS_OF_CODES
    return position == 0 and row[1].source() in known.descriptions


def _is_known_outside(
    document: Document,
    segment: Segment,
    known: KnownTexts,
) -> bool:
    text = plain(segment.text)
    if (
        text in FIXED_PHRASES
        or known.fits(Kind.OWN_COMPANY, text)
        or DASHES.fullmatch(text)
        or _is_the_page_number(text, segment.page, known.page_count)
    ):
        return True
    if kind := _kind_of(text, known):
        return any(
            known.fits(kind, value.text) for value in _values_at(document, segment)
        )
    label, _, value = segment.text.partition(":")
    if known.is_a_value(_kind_of(label, known), value.strip()):
        return True
    return any(
        known.is_a_value(_kind_of(label.text, known), segment.text)
        for label in (document.left_of(segment), document.above(segment))
        if label
    )


def _is_the_page_number(text: str, page: int, page_count: int) -> bool:
    found = PAGE_NUMBER.fullmatch(text)
    return found is not None and [int(each) for each in found.groups() if each] == [
        page,
        page_count,
    ]


def _kind_of(label: str, known: KnownTexts) -> Kind | None:
    text = plain(label).removesuffix(":").strip()
    if found := TAX_LABEL.fullmatch(text):
        rate = int(found[1] or found[2])
        return Kind.TAX if known.is_the_tax_rate(rate) else None
    return LABELS.get(text)


def _values_at(document: Document, label: Segment) -> Iterator[Segment]:
    row = document.rows[label.row - 1]
    yield from row[row.index(label) + 1 :][:1]
    for below in document.rows[label.row : label.row + 1]:
        yield from (each for each in below if document.above(each) == label)

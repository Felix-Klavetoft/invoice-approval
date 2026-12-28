import re
from dataclasses import dataclass
from enum import Enum, auto
from typing import NamedTuple
lazy from collections.abc import Sequence
lazy from decimal import Decimal

from invoice_approval.reading.labels import AMOUNTS, MONEY_NAMES, Label, read_label
from invoice_approval.reading.model_answer import PlacedItem
from invoice_approval.reading.printed import (
    ENDS_WITH_MONEY,
    LOOKS_LIKE_MONEY,
    NUMBER,
    PAGE_NUMBER,
    PERCENT,
    is_a_lost_sign,
    read_money,
    read_number,
)
from invoice_approval.reading.reader import Found, LineItem
from invoice_approval.reading.values import (
    NO_SOURCE,
    NOT_ANSWERED,
    Printed,
    settle,
    turn_down,
)
lazy from invoice_approval.reading.model_answer import CopiedItem
lazy from invoice_approval.reading.page import Document, Row, Segment
lazy from invoice_approval.reading.reader import Source, Value


class Column(Enum):
    DESCRIPTION = auto()
    ITEM = auto()
    QUANTITY = auto()
    UNIT_PRICE = auto()
    NET = auto()
    TAX = auto()
    AMOUNT = auto()


HEADINGS = {
    column: re.compile(pattern)
    for column, pattern in {
        Column.DESCRIPTION: r"(?:item )?description|details|goods|products?|articles?"
        r"|services?",
        Column.ITEM: r"items?",
        Column.QUANTITY: r"qty|quantity|units|pcs|pieces|hours",
        Column.UNIT_PRICE: r"(?:unit |item |net )?price(?: (?:each|per unit))?"
        r"|unit cost|rate",
        Column.NET: r"net(?: (?:amount|total))?",
        Column.TAX: r"(?:vat|tax|gst)(?: amount)?",
        Column.AMOUNT: r"(?:line |gross )?(?:amount|total)|gross|sum",
    }.items()
}
NUMBER_COLUMNS = (Column.QUANTITY, Column.UNIT_PRICE, Column.AMOUNT)
FEWEST_HEADINGS = 3
AT_A_PRICE = re.compile(rf"(?P<quantity>{NUMBER})\s*@\s*(?P<unit_price>.+)")
HAS_A_PRICE = re.compile(rf".*(?:\d\s*@|@\s*[^\s\d]{{0,4}}{NUMBER}(?!\s*%|[\d.,])).*")
ITEM_CODE = re.compile(r"(?=\S*\d)[A-Z\d][A-Z\d./-]*")

LEFT_OUT = LineItem(NOT_ANSWERED, NOT_ANSWERED, NOT_ANSWERED, NOT_ANSWERED)
CELLS_THAT_TIE_AN_ANSWER_TO_AN_ITEM = 2


class Cell(NamedTuple):
    readings: frozenset[Decimal]
    source: Source


@dataclass(frozen=True)
class PrintedItem:
    row: int
    name_row: int
    description: Source | None
    quantity: Cell | None
    unit_price: Cell | None
    amount: Cell | None

    @property
    def adds_up(self) -> bool:
        cells = (self.quantity, self.unit_price, self.amount)
        numbers = [
            number
            for cell in cells
            if cell and len(cell.readings) == 1
            for number in cell.readings
        ]
        if len(numbers) != len(cells):
            return False
        [quantity, unit_price, amount] = numbers
        return quantity * unit_price == amount


NOTHING_PRINTED = PrintedItem(0, 0, None, None, None, None)


@dataclass(frozen=True)
class Tables:
    rows: frozenset[int]
    heading_rows: frozenset[int]
    items: tuple[PrintedItem, ...]

    @property
    def name_rows(self) -> frozenset[int]:
        return frozenset(item.name_row for item in self.items) - {
            item.row for item in self.items
        }


type Cells = dict[Column, list[Segment]]


def find_tables(document: Document) -> Tables:
    table_rows: set[int] = set()
    heading_rows: set[int] = set()
    items: list[PrintedItem] = []
    columns: dict[Column, Segment] = {}
    is_before_the_sums = False
    for number, row in enumerate(document.rows, 1):
        if headings := _read_headings(row):
            table_rows.add(number)
            heading_rows.add(number)
            columns = headings
            is_before_the_sums = True
            continue
        if PAGE_NUMBER.fullmatch(" ".join(segment.text for segment in row)):
            continue
        if any(HAS_A_PRICE.fullmatch(segment.text) for segment in row):
            item, item_rows = _at_a_price(document, row, table_rows)
            items.append(item)
            table_rows |= item_rows
            is_before_the_sums = True
            continue
        cells = _place(row, columns)
        item = _read_cells(document, row, cells)
        numbers = sum(
            _has_digit([each for each in cells.get(column, []) if not _is_label(each)])
            for column in NUMBER_COLUMNS
        )
        begins_a_table = len(row) >= FEWEST_HEADINGS and not _has_number(row)
        is_labelled = _is_labelled(
            row,
            cells,
            numbers,
            is_before_the_sums=is_before_the_sums,
        )
        if is_labelled and not item.adds_up:
            is_before_the_sums = False
        elif numbers > 1 or (
            is_before_the_sums
            and (numbers or begins_a_table or ENDS_WITH_MONEY.fullmatch(row[-1].text))
        ):
            items.append(item)
            if not begins_a_table:
                table_rows.add(number)
        if begins_a_table:
            columns = {}
    return Tables(frozenset(table_rows), frozenset(heading_rows), tuple(items))


def match_items(
    answers: Sequence[CopiedItem],
    tables: Tables,
) -> tuple[LineItem, ...]:
    left = list(tables.items)
    matched: list[tuple[int, LineItem]] = []
    unmatched: list[CopiedItem] = []
    for answer in answers:
        printed = max(
            left,
            key=lambda item: (_count_same(answer, item), -abs(item.row - answer.row)),
            default=None,
        )
        if printed is None or not _is_about(answer, printed):
            unmatched.append(answer)
            continue
        left.remove(printed)
        matched.append((printed.row, _compare(answer, printed)))
    without_source: list[LineItem] = []
    for answer in unmatched:
        printed = _find_by_place(answer, tables)
        if printed not in left:
            without_source.append(_compare(answer, NOTHING_PRINTED))
            continue
        left.remove(printed)
        matched.append((printed.row, _compare(answer, printed)))
    matched += [(item.row, LEFT_OUT) for item in left]
    in_page_order = sorted(matched, key=lambda each: each[0])
    return (*(line for _, line in in_page_order), *without_source) or (LEFT_OUT,)


def is_heading(text: str) -> bool:
    return _read_heading(text) is not None


def _read_heading(text: str) -> Column | None:
    words = re.sub(r"[^\w]", " ", MONEY_NAMES.sub(" ", text)).casefold().split()
    matches = (
        column
        for column, pattern in HEADINGS.items()
        if pattern.fullmatch(" ".join(words))
    )
    return next(matches, None)


def _read_headings(row: Row) -> dict[Column, Segment] | None:
    columns: dict[Column, Segment] = {}
    for segment in row:
        if column := _read_heading(segment.text):
            if column in columns:
                return None
            columns[column] = segment
    if Column.DESCRIPTION not in columns and Column.ITEM in columns:
        columns[Column.DESCRIPTION] = columns[Column.ITEM]
    columns.pop(Column.ITEM, None)
    if Column.AMOUNT not in columns and Column.NET in columns:
        columns[Column.AMOUNT] = columns.pop(Column.NET)
    needed = columns.keys() & {Column.DESCRIPTION, *NUMBER_COLUMNS}
    return columns if len(needed) >= FEWEST_HEADINGS else None


def _place(row: Row, columns: dict[Column, Segment]) -> Cells:
    cells: Cells = {}
    for segment in row:
        overlaps = {
            column: heading.overlap(segment) for column, heading in columns.items()
        }
        column = max(overlaps, key=lambda each: overlaps[each], default=None)
        if column and overlaps[column] > 0:
            cells.setdefault(column, []).append(segment)
    return cells


def _read_cells(document: Document, row: Row, cells: Cells) -> PrintedItem:
    def only(column: Column) -> Segment | None:
        found = cells.get(column, [])
        return found[0] if len(found) == 1 else None

    description = only(Column.DESCRIPTION)
    if description and _goes_on_in_another_row(document, description):
        description = None
    source = description.source() if description else None
    if any(is_a_lost_sign(segment.text) for segment in row):
        return PrintedItem(row[0].row, row[0].row, source, None, None, None)
    quantity = only(Column.QUANTITY)
    amount = _money_cell(only(Column.AMOUNT))
    if Column.NET in cells:
        net, tax = _money_cell(only(Column.NET)), _money_cell(only(Column.TAX))
        amount = net if _is_the_sum(amount, net, tax) else None
    return PrintedItem(
        row[0].row,
        row[0].row,
        source,
        _cell(read_number(quantity.text), quantity.source()) if quantity else None,
        _money_cell(only(Column.UNIT_PRICE)),
        amount,
    )


def _goes_on_in_another_row(document: Document, description: Segment) -> bool:
    below = (
        segment
        for row in document.rows[description.row : description.row + 1]
        for segment in row
        if document.above(segment) == description
    )
    return any(
        segment is not None
        and segment.overlap(description) > 0
        and document.rows[segment.row - 1] == (segment,)
        and not _is_a_sum(segment.text)
        and not is_heading(segment.text)
        and not PAGE_NUMBER.fullmatch(segment.text)
        for segment in (document.above(description), *below)
    )


def _is_a_sum(text: str) -> bool:
    part = read_label(text)
    return (
        part is not None
        and part.label in AMOUNTS
        and LOOKS_LIKE_MONEY.fullmatch(text) is not None
    )


def _is_the_sum(whole: Cell | None, *parts: Cell | None) -> bool:
    numbers = [
        number
        for cell in (whole, *parts)
        if cell and len(cell.readings) == 1
        for number in cell.readings
    ]
    return len(numbers) == len(parts) + 1 and numbers[0] == sum(numbers[1:])


def _is_labelled(
    row: Row,
    cells: Cells,
    numbers: int,
    *,
    is_before_the_sums: bool,
) -> bool:
    descriptions = cells.get(Column.DESCRIPTION, [])
    for segment in row:
        part = read_label(segment.text)
        if part is None:
            continue
        is_sum = part.label in AMOUNTS
        if is_sum and not is_before_the_sums:
            return True
        if numbers <= 1 and (is_sum or segment not in descriptions):
            return True
        is_of_the_row = segment in descriptions or not descriptions
        if is_of_the_row and is_sum and part.label != Label.OTHER_AMOUNT:
            return True
    return False


def _is_label(segment: Segment) -> bool:
    return read_label(segment.text) is not None


def _has_number(row: Row) -> bool:
    return any(re.search(r"\d", PERCENT.sub("", segment.text)) for segment in row)


def _has_digit(segments: Sequence[Segment]) -> bool:
    return any(letter.isdigit() for segment in segments for letter in segment.text)


def _at_a_price(
    document: Document,
    row: Row,
    table_rows: set[int],
) -> tuple[PrintedItem, set[int]]:
    number = row[0].row
    position, segment = next(
        (position, segment)
        for position, segment in enumerate(row)
        if HAS_A_PRICE.fullmatch(segment.text)
    )
    before = row[:position] or _texts_above(document, row, table_rows)
    texts = [each for each in before if not ITEM_CODE.fullmatch(each.text)]
    description = texts[0].source() if len(texts) == 1 else None
    name_row = texts[0].row if description else number
    rows = {number, name_row}
    found = AT_A_PRICE.fullmatch(segment.text)
    if found is None or any(is_a_lost_sign(each.text) for each in row):
        return PrintedItem(number, name_row, description, None, None, None), rows
    amount = row[position + 1] if len(row) == position + 2 else None
    item = PrintedItem(
        number,
        name_row,
        description,
        _cell(
            read_number(found["quantity"]),
            segment.source(0, found.end("quantity")),
        ),
        _cell(
            read_money(found["unit_price"]),
            segment.source(found.start("unit_price")),
        ),
        _money_cell(amount),
    )
    return item, rows


def _texts_above(document: Document, row: Row, table_rows: set[int]) -> Row:
    number = row[0].row - 1
    if number == 0 or number in table_rows:
        return ()
    return tuple(
        each
        for each in document.rows[number - 1]
        if each.page == row[0].page and any(letter.isalpha() for letter in each.text)
    )


def _cell(readings: frozenset[Decimal], source: Source) -> Cell | None:
    return Cell(readings, source) if readings else None


def _money_cell(segment: Segment | None) -> Cell | None:
    return _cell(read_money(segment.text), segment.source()) if segment else None


def _compare(answer: CopiedItem, printed: PrintedItem) -> LineItem:
    with_price = AT_A_PRICE.fullmatch(answer.quantity)
    quantity = with_price["quantity"] if with_price else answer.quantity
    return LineItem(
        _same_text(answer.description, printed.description),
        _same_number(quantity, printed.quantity),
        _same_number(answer.unit_price, printed.unit_price),
        _same_number(answer.amount, printed.amount),
    )


def _is_about(answer: CopiedItem, printed: PrintedItem) -> bool:
    return (
        _same_text(answer.description, printed.description) != NO_SOURCE
        or _count_same(answer, printed) >= CELLS_THAT_TIE_AN_ANSWER_TO_AN_ITEM
    )


def _find_by_place(answer: CopiedItem, tables: Tables) -> PrintedItem | None:
    rows = answer.rows_of_right_cells if isinstance(answer, PlacedItem) else ()
    items = [item for item in tables.items if item.row in rows]
    return items[0] if len(items) == 1 else None


def _count_same(answer: CopiedItem, printed: PrintedItem) -> int:
    compared = _compare(answer, printed)
    cells = (
        compared.description,
        compared.quantity,
        compared.unit_price,
        compared.amount,
    )
    return sum(cell != NO_SOURCE for cell in cells)


def _same_text(answer: str, printed: Source | None) -> Value[str]:
    if printed is None or " ".join(answer.split()) != printed.text:
        return turn_down(NO_SOURCE, answer)
    return Found(printed.text, (printed,))


def _same_number(answer: str, printed: Cell | None) -> Value[Decimal]:
    if printed is None or read_money(answer) != printed.readings:
        return turn_down(NO_SOURCE, answer)
    return turn_down(settle([Printed(printed.readings, printed.source, 1)]), answer)

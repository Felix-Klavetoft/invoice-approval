from dataclasses import dataclass
from itertools import batched
lazy from collections.abc import Iterator

lazy from invoice_approval.reading.line_items import Tables
lazy from invoice_approval.reading.page import Document

MOST_LINES_IN_AN_ANSWER = 10
MOST_LINES = 100


@dataclass(frozen=True)
class RowsOfItems:
    shown: tuple[int, ...]
    asked_for: tuple[int, ...]


def rows_without_items(document: Document, tables: Tables) -> list[int]:
    of_items = (tables.rows - tables.heading_rows) | {item.row for item in tables.items}
    return [
        number for number in range(1, len(document.rows) + 1) if number not in of_items
    ]


def split_items(document: Document, tables: Tables) -> Iterator[RowsOfItems]:
    [first_item, *_] = tables.items
    last_item_row = tables.items[-1].row
    first_row = min(tables.rows - tables.heading_rows | {first_item.row})
    before = max(
        (row for row in tables.heading_rows if row < first_row),
        default=first_row - 1,
    )
    for items in batched(tables.items, MOST_LINES_IN_AN_ANSWER, strict=False):
        end = items[-1].row
        if end == last_item_row:
            end = len(document.rows)
        rows = range(before + 1, end + 1)
        headings = [row for row in tables.heading_rows if row <= before]
        yield RowsOfItems(
            shown=(*([max(headings)] if headings else []), *rows),
            asked_for=tuple(
                row for row in rows if row not in tables.heading_rows | tables.name_rows
            ),
        )
        before = end

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, TypeAdapter

from trials.reading.invoices import INVOICES
from trials.reading.page import Row, Segment, into_rows, join_letters

if TYPE_CHECKING:
    from trials.reading.invoices import Invoice

ROWS = TypeAdapter(dict[str, list[Row]])


class Letter(BaseModel):
    text: str
    x0: float
    top: float
    x1: float
    bottom: float


class Page(BaseModel):
    chars: list[Letter]


class Document(BaseModel):
    pages: list[Page]


def read_letters(file: Path) -> list[Row]:
    [page] = Document.model_validate_json(file.read_bytes()).pages
    return into_rows(
        join_letters(
            Segment(letter.text, letter.x0, letter.top, letter.x1, letter.bottom)
            for letter in page.chars
        ),
    )


def drawn_rows(invoice: Invoice) -> list[Row]:
    return into_rows(
        Segment(each.text, each.left, each.top, each.left, each.top + each.size)
        for each in invoice.layout.draw(invoice)
        if each.text
    )


def texts(rows: list[Row]) -> list[list[str]]:
    return [[segment.text for segment in row] for row in rows]


def main() -> None:
    folder = Path(sys.argv[1])
    rows = {name: read_letters(folder / f"{name}.json") for name in INVOICES}
    Path(sys.argv[2]).write_bytes(ROWS.dump_json(rows))
    same = [
        name
        for name, invoice in INVOICES.items()
        if texts(rows[name]) == texts(drawn_rows(invoice))
    ]
    sys.stdout.write(
        f"rows with the same texts as the ones that were drawn: {len(same)} of "
        f"{len(INVOICES)} invoices\n",
    )


if __name__ == "__main__":
    main()

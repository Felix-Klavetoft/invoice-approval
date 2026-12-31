from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from typing import Any, NamedTuple
from unittest.mock import patch
lazy from collections.abc import Callable, Iterable

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from invoice_approval.reading import pdf_text
from invoice_approval.reading.document_check import DocumentCheck, check_document
from invoice_approval.sample_invoices.sheet import Font

type PdfCanvas = Any
type Drawing = Callable[[PdfCanvas], object]

SAVED = "ZZ00417720953318640257"
OTHER = "ZZ00880134629907715346"
OTHER_IN_GROUPS = "ZZ00 8801 3462 9907 7153 46"
SAVED_AT = (190, 700)
FREE = 600
CHECKS_AT_ONCE = 4


class Pen(NamedTuple):
    color: str = "#000000"
    size: float = 10
    font: str = Font.SERIF


BLACK_PEN = Pen()


def write(
    canvas: PdfCanvas,
    text: str,
    at: tuple[float, float] = (50, FREE),
    pen: Pen = BLACK_PEN,
) -> None:
    canvas.setFont(pen.font, pen.size)
    canvas.setFillColor(HexColor(pen.color))
    canvas.drawString(*at, text)


def page(drawing: Drawing) -> bytes:
    file = BytesIO()
    canvas: Any = Canvas(file, invariant=1)
    drawing(canvas)
    canvas.save()
    return file.getvalue()


def invoice_with(drawing: Drawing) -> bytes:
    def draw(canvas: PdfCanvas) -> None:
        _write_invoice(canvas)
        drawing(canvas)

    return page(draw)


def _write_invoice(canvas: PdfCanvas) -> None:
    write(canvas, "INVOICE", (50, 780))
    write(canvas, "Invoice number", (50, 740))
    write(canvas, "TH26-7001", (190, 740))
    write(canvas, "Pay to bank account", (50, 700))
    write(canvas, SAVED, SAVED_AT)


def with_rows(*rows: str) -> bytes:
    return invoice_with(lambda canvas: _write_rows(canvas, rows))


def with_a_second_page(first: str, *second: str) -> bytes:
    def draw(canvas: PdfCanvas) -> None:
        _write_rows(canvas, [first])
        canvas.showPage()
        _write_rows(canvas, second)

    return invoice_with(draw)


def _write_rows(canvas: PdfCanvas, rows: Iterable[str]) -> None:
    for number, row in enumerate(rows):
        for column, text in enumerate(row.split(" | ")):
            write(canvas, text, (50 + 170 * column, FREE - 20 * number))


def check_all(pdfs: Iterable[bytes]) -> list[DocumentCheck]:
    enough_on_a_slow_machine = patch.object(pdf_text, "MAX_SECONDS", 60)
    with enough_on_a_slow_machine, ThreadPoolExecutor(CHECKS_AT_ONCE) as pool:
        return list(pool.map(check_document, pdfs))

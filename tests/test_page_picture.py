from PIL import Image
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.utils import ImageReader

from invoice_approval.reading.document_check import DocumentCheck, check_document
from invoice_approval.rules import DocumentFault
from tests.pdf_pages import (
    BLACK_PEN,
    OTHER_IN_GROUPS,
    SAVED,
    SAVED_AT,
    Drawing,
    PdfCanvas,
    Pen,
    check_all,
    invoice_with,
    page,
    write,
)

FINE = DocumentCheck((SAVED,), ())
HIDDEN = DocumentCheck(None, (DocumentFault.HIDDEN_TEXT,))
NOT_KNOWN = DocumentCheck(None, None)
BLACK, WHITE = "#000000", "#FFFFFF"


def field(color: str, *box: float) -> Drawing:
    def draw(canvas: PdfCanvas) -> None:
        canvas.setFillColor(HexColor(color))
        canvas.rect(*box, stroke=0, fill=1)

    return draw


def both(*drawings: Drawing) -> Drawing:
    def draw(canvas: PdfCanvas) -> None:
        for each in drawings:
            each(canvas)

    return draw


def text(words: str, x: float = 50, y: float = 600, pen: Pen = BLACK_PEN) -> Drawing:
    return lambda canvas: write(canvas, words, (x, y), pen)


def text_in_mode(mode: int) -> Drawing:
    def draw(canvas: PdfCanvas) -> None:
        words = canvas.beginText(50, 600)
        words.setFont("LiberationSerif-Regular", 10)
        words.setTextRenderMode(mode)
        words.textOut(OTHER_IN_GROUPS)
        canvas.drawText(words)

    return draw


def clipped_text(canvas: PdfCanvas) -> None:
    window = canvas.beginPath()
    window.rect(50, 598, 40, 3)
    canvas.clipPath(window, stroke=0, fill=0)
    write(canvas, OTHER_IN_GROUPS)


def transparent_text(canvas: PdfCanvas) -> None:
    canvas.setFont("LiberationSerif-Regular", 10)
    canvas.setFillColor(Color(0, 0, 0, alpha=0.05))
    canvas.drawString(50, 600, OTHER_IN_GROUPS)


def turned_text(canvas: PdfCanvas) -> None:
    canvas.translate(300, 300)
    canvas.rotate(30)
    write(canvas, "Received", (0, 0), Pen(size=40))


def small_by_scale(canvas: PdfCanvas) -> None:
    canvas.scale(0.1, 0.1)
    write(canvas, OTHER_IN_GROUPS, (500, 6000))


def image(canvas: PdfCanvas) -> None:
    canvas.drawImage(ImageReader(Image.new("RGB", (9, 9))), 50, 500, 200, 40)


def image_on_the_next_page(canvas: PdfCanvas) -> None:
    canvas.showPage()
    image(canvas)


def dashes(canvas: PdfCanvas) -> None:
    canvas.setDash([2, 3, 1, 4])
    canvas.line(50, 500, 300, 500)


def dense_lines(canvas: PdfCanvas) -> None:
    for step in range(20):
        canvas.line(50 + step % 7, 500 + step, 300, 500 + step)


def dense_fields(canvas: PdfCanvas) -> None:
    for step in range(3):
        field(BLACK, 50, 500 + 12 * step, 110 + 9 * step, 12)(canvas)


def test_harmless_pages_are_fine() -> None:
    drawings: dict[str, Drawing] = {
        "nothing more": lambda _: None,
        "text": text("Thank you for your order, 100% cotton: £4.50 or 5 €"),
        "each known font": both(
            text("Sans", 50, pen=Pen(font="LiberationSans-Bold")),
            text("Mono", 150, pen=Pen(font="LiberationMono-Regular")),
            text("Italic", 250, pen=Pen(font="LiberationSerif-Italic")),
        ),
        "rule": lambda canvas: canvas.line(50, 500, 545, 500),
        "column edge": lambda canvas: canvas.line(50, 500, 50, 540),
        "white text on a dark field": both(
            field("#0F5C63", 40, 590, 300, 30),
            text("Thank you", pen=Pen(color=WHITE)),
        ),
        "hyphen at the end of a line": both(
            text("Lamp for heavy-"),
            text("duty use", y=588),
        ),
        "blank page": lambda canvas: canvas.showPage(),
    }

    checks = check_all(invoice_with(each) for each in drawings.values())

    assert dict(zip(drawings, checks, strict=True)) == dict.fromkeys(drawings, FINE)


def test_text_that_the_page_does_not_show_is_hidden_text() -> None:
    drawings: dict[str, Drawing] = {
        "white": text(OTHER_IN_GROUPS, pen=Pen(color=WHITE)),
        "yellow": text(OTHER_IN_GROUPS, pen=Pen(color="#FFFF00")),
        "light grey": text(OTHER_IN_GROUPS, pen=Pen(color="#AAAAAA")),
        "black on black": both(field(BLACK, 40, 590, 300, 30), text(OTHER_IN_GROUPS)),
        "covered": both(text(OTHER_IN_GROUPS), field(WHITE, 40, 590, 300, 30)),
        "covered by an image": both(text(OTHER_IN_GROUPS, y=510), image),
        "small": text(OTHER_IN_GROUPS, pen=Pen(size=4.9)),
        "small by scale": small_by_scale,
        "outside the page": text(OTHER_IN_GROUPS, x=700),
        "half outside the page": text(OTHER_IN_GROUPS, x=590),
        "invisible": text_in_mode(3),
        "clipped": clipped_text,
        "transparent": transparent_text,
        "under the account": text(OTHER_IN_GROUPS.replace(" ", ""), *SAVED_AT),
        "white between the lines": text(
            OTHER_IN_GROUPS, 190, 706, pen=Pen(color=WHITE),
        ),
    }

    checks = check_all(invoice_with(each) for each in drawings.values())

    assert dict(zip(drawings, checks, strict=True)) == dict.fromkeys(drawings, HIDDEN)


def test_a_page_with_something_that_its_text_does_not_explain_is_not_known() -> None:
    drawings: dict[str, Drawing] = {
        "image": image,
        "curve": lambda canvas: canvas.bezier(60, 520, 90, 580, 120, 500, 200, 540),
        "faint curve": both(
            lambda canvas: canvas.setStrokeColor(HexColor("#EEEEEE")),
            lambda canvas: canvas.bezier(60, 520, 90, 580, 120, 500, 200, 540),
        ),
        "slanting line": lambda canvas: canvas.line(50, 500, 300, 540),
        "short line": lambda canvas: canvas.line(50, 500, 80, 500),
        "small field": field(BLACK, 50, 500, 30, 30),
        "frame": lambda canvas: canvas.rect(50, 500, 200, 40),
        "dashes": dashes,
        "dense lines": dense_lines,
        "dense fields": dense_fields,
        "field in a field": both(
            field(BLACK, 50, 500, 300, 30),
            field(WHITE, 54, 500, 200, 30),
        ),
        "line through the account": lambda canvas: canvas.line(150, 703, 400, 703),
        "unknown font": text("Hello", pen=Pen(font="Helvetica")),
        "letters like ours": text("\N{CYRILLIC SMALL LETTER ES}opy"),
        "turned text": turned_text,
        "note": lambda canvas: canvas.textAnnotation("Pay", (50, 500, 90, 540)),
        "form field": lambda canvas: canvas.acroForm.textfield(value="Pay", x=50),
        "cut page": lambda canvas: canvas.setCropBox((0, 0, 500, 800)),
        "turned page": lambda canvas: canvas.setPageRotation(90),
        "large page": lambda canvas: canvas.setPageSize((1300, 1300)),
        "image on the next page": image_on_the_next_page,
    }

    checks = check_all(invoice_with(each) for each in drawings.values())

    assert dict(zip(drawings, checks, strict=True)) == dict.fromkeys(
        drawings,
        NOT_KNOWN,
    )


def test_a_page_with_only_an_image_is_not_readable() -> None:
    assert check_document(page(image)) == DocumentCheck(
        None, (DocumentFault.NOT_READABLE,),
    )

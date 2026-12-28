from dataclasses import dataclass
from enum import Enum, StrEnum
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from invoice_approval.sample_invoices.answers import Place, Shown

BLACK = "#000000"
FONT_METRICS: Any = pdfmetrics
FONT_FILES = Path(__file__).parents[1] / "fonts"


class Font(StrEnum):
    SERIF = "LiberationSerif-Regular"
    SERIF_BOLD = "LiberationSerif-Bold"
    SERIF_ITALIC = "LiberationSerif-Italic"
    SANS = "LiberationSans-Regular"
    SANS_BOLD = "LiberationSans-Bold"
    MONO = "LiberationMono-Regular"
    MONO_BOLD = "LiberationMono-Bold"


def _register(font: Font) -> tuple[float, float]:
    embedded = TTFont(font, FONT_FILES / f"{font}.ttf")
    FONT_METRICS.registerFont(embedded)
    face: Any = embedded.face
    face.seek_table("hhea")
    face.skip(4)
    ascent, descent = face.read_short(), face.read_short()
    return ascent / face.unitsPerEm, descent / face.unitsPerEm


ASCENT_AND_DESCENT = {font: _register(font) for font in Font}


class Point(NamedTuple):
    x: float
    y: float


class Align(Enum):
    LEFT = 0.0
    CENTER = 0.5
    RIGHT = 1.0


@dataclass(frozen=True)
class Style:
    font: Font
    size: float
    align: Align = Align.LEFT
    color: str = BLACK


class Sheet:
    def __init__(self) -> None:
        self._file = BytesIO()
        self._canvas: Any = Canvas(self._file, pagesize=A4, invariant=1)
        self._page = 1

    def text(self, text: str, at: Point, style: Style) -> Place:
        width = FONT_METRICS.stringWidth(text, style.font, style.size)
        ascent, descent = ASCENT_AND_DESCENT[style.font]
        left = at.x - width * style.align.value
        self._canvas.setFont(style.font, style.size)
        self._canvas.setFillColor(HexColor(style.color))
        self._canvas.drawString(left, at.y, text)
        return Place(
            page=self._page,
            left=round(left, 2),
            bottom=round(at.y + descent * style.size, 2),
            right=round(left + width, 2),
            top=round(at.y + ascent * style.size, 2),
        )

    def text_read_as(self, read: str, shown: str, at: Point, style: Style) -> None:
        name = "InvoiceFont"
        font: Any = TTFont(name, FONT_FILES / f"{style.font}.ttf")
        font.face.name = name.encode()
        glyphs = font.face.charToGlyph
        shown_glyphs = [glyphs[ord(character)] for character in shown]
        glyphs.update(zip(map(ord, read), shown_glyphs, strict=True))
        font.unregister()
        FONT_METRICS.registerFont(font)
        self._canvas.setFont(name, style.size)
        self._canvas.setFillColor(HexColor(style.color))
        self._canvas.drawString(*at, read)

    def show[T](self, value: T, text: str, at: Point, style: Style) -> Shown[T]:
        return Shown(value, text, self.text(text, at, style))

    def line(self, start: Point, end: Point, color: str = BLACK) -> None:
        self._canvas.setStrokeColor(HexColor(color))
        self._canvas.setLineWidth(0.7)
        self._canvas.line(*start, *end)

    def fill(self, lower_left: Point, upper_right: Point, color: str) -> None:
        self._canvas.setFillColor(HexColor(color))
        self._canvas.rect(
            *lower_left,
            upper_right.x - lower_left.x,
            upper_right.y - lower_left.y,
            stroke=0,
            fill=1,
        )

    def next_page(self) -> None:
        self._canvas.showPage()
        self._page += 1

    def pad(self, byte_count: int) -> None:
        self._canvas.addLiteral(" " * byte_count)

    def encrypt(self, password: str) -> None:
        self._canvas.setEncrypt(password)

    def finish(self) -> bytes:
        self._canvas.save()
        return self._file.getvalue()

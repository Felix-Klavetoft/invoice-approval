from ctypes import (
    c_double,
    c_float,
    c_int,
    c_ubyte,
    c_uint,
    c_ushort,
    c_void_p,
    cast,
    create_string_buffer,
)
from itertools import combinations
from math import isclose
from pathlib import Path
from typing import Any, NamedTuple
lazy from collections.abc import Callable, Iterable, Iterator

lazy from PIL import Image

from invoice_approval.reading.pdf_text import character_at, functions
lazy from invoice_approval.reading.pdf_text import PdfDocument

FONT_FILES = sorted((Path(__file__).parents[1] / "fonts").glob("*.ttf"))
KNOWN_LETTERS = frozenset(
    [
        *map(chr, range(0x21, 0x7F)),
        *map(chr, range(0xA1, 0x100)),
        *"\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}€“”•…™",
    ],
)
PIXELS_PER_POINT = 3
LONGEST_FONT_NAME = 200
SHORTEST_ACROSS = 100
SHORTEST_UPWARDS = 36
THICKEST_LINE = 2
LOWEST_FIELD = 10
LEAST_DISTANCE = 10

type Color = tuple[int, int, int]
type PdfObject = Any
type PdfPage = Any


class Box(NamedTuple):
    left: float
    bottom: float
    right: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom


class Glyph(NamedTuple):
    text: str
    font: int | None
    font_name: str
    size: float
    x: float
    y: float
    color: Color
    box: Box
    is_upright: bool
    is_embedded: bool

    @property
    def can_be_redrawn(self) -> bool:
        return self.is_upright and self.is_embedded and self.text in KNOWN_LETTERS


class Shape(NamedTuple):
    box: Box
    color: Color
    line_width: float | None

    @property
    def is_across(self) -> bool:
        return self.box.width >= SHORTEST_ACROSS

    @property
    def is_a_rule_or_a_field(self) -> bool:
        width, height = self.box.width, self.box.height
        thickness = min(width, height) if self.line_width is None else self.line_width
        if self.is_across:
            is_a_field = self.line_width is None and height >= LOWEST_FIELD
            return is_a_field or thickness <= THICKEST_LINE
        return height >= SHORTEST_UPWARDS and thickness <= THICKEST_LINE

    def crowds(self, other: Shape) -> bool:
        if self.is_across != other.is_across:
            return False
        margins = (0, LEAST_DISTANCE) if self.is_across else (LEAST_DISTANCE, 0)
        beside, above = margins
        return (
            self.box.left < other.box.right + beside
            and other.box.left < self.box.right + beside
            and self.box.bottom < other.box.top + above
            and other.box.bottom < self.box.top + above
        )


def read_glyphs(text: PdfObject) -> Iterator[Glyph]:
    for index in range(text.count_chars()):
        letter = character_at(text, index)
        if functions.FPDFText_IsGenerated(text, index) or letter.isspace():
            continue
        font = functions.FPDFTextObj_GetFont(
            functions.FPDFText_GetTextObject(text, index),
        )
        matrix = functions.FS_MATRIX()
        functions.FPDFText_GetMatrix(text, index, matrix)
        x, y = c_double(), c_double()
        functions.FPDFText_GetCharOrigin(text, index, x, y)
        yield Glyph(
            text=letter,
            font=cast(font, c_void_p).value,
            font_name=_name_of(font),
            size=functions.FPDFText_GetFontSize(text, index) * matrix.a,
            x=x.value,
            y=y.value,
            color=_color(functions.FPDFText_GetFillColor, text, index),
            box=Box(*text.get_charbox(index)),
            is_upright=isclose(matrix.a, matrix.d, rel_tol=0.001)
            and matrix.b == matrix.c == 0,
            is_embedded=functions.FPDFFont_GetIsEmbedded(font) == 1,
        )


def _name_of(font: PdfObject) -> str:
    name = create_string_buffer(LONGEST_FONT_NAME)
    functions.FPDFFont_GetBaseFontName(font, name, LONGEST_FONT_NAME)
    return name.value.decode(errors="replace")


def find_rules_and_fields(page: PdfPage) -> list[Shape]:
    shapes = [
        shape
        for path in page.get_objects([functions.FPDF_PAGEOBJ_PATH], max_depth=1)
        if (shape := _read_shape(path)) and shape.is_a_rule_or_a_field
    ]
    crowded = {
        shape
        for pair in combinations(shapes, 2)
        if pair[0].crowds(pair[1])
        for shape in pair
    }
    return [shape for shape in shapes if shape not in crowded]


def _read_shape(path: PdfObject) -> Shape | None:
    is_filled, is_drawn, line_width = c_int(), c_int(), c_float()
    functions.FPDFPath_GetDrawMode(path, is_filled, is_drawn)
    functions.FPDFPageObj_GetStrokeWidth(path, line_width)
    left, bottom, right, top = path.get_bounds()
    if is_filled.value and not is_drawn.value:
        color = _color(functions.FPDFPageObj_GetFillColor, path)
        return Shape(Box(left, bottom, right, top), color, None)
    if is_drawn.value and not is_filled.value:
        width = line_width.value
        color = _color(functions.FPDFPageObj_GetStrokeColor, path)
        box = Box(left + width, bottom + width, right - width, top - width)
        return Shape(box, color, width)
    return None


def _color(read: Callable[..., object], *source: PdfObject) -> Color:
    red, green, blue, alpha = c_uint(), c_uint(), c_uint(), c_uint()
    read(*source, red, green, blue, alpha)
    return red.value, green.value, blue.value


def load_font(document: PdfDocument, file: Path) -> PdfObject:
    data = file.read_bytes()
    return functions.FPDFText_LoadFont(
        document,
        (c_ubyte * len(data)).from_buffer_copy(data),
        len(data),
        functions.FPDF_FONT_TRUETYPE,
        1,
    )


def draw_glyph(page: PdfPage, font: PdfObject, glyph: Glyph) -> Box:
    letter = functions.FPDFPageObj_CreateTextObj(page.pdf, font, glyph.size)
    functions.FPDFText_SetText(letter, (c_ushort * 2)(ord(glyph.text), 0))
    functions.FPDFPageObj_Transform(letter, 1, 0, 0, 1, glyph.x, glyph.y)
    functions.FPDFPageObj_SetFillColor(letter, *glyph.color, 255)
    functions.FPDFPage_InsertObject(page, letter)
    edges = [c_float() for _ in range(4)]
    functions.FPDFPageObj_GetBounds(letter, *edges)
    return Box(*(edge.value for edge in edges))


def draw_page(
    document: PdfDocument,
    size: tuple[float, float],
    shapes: Iterable[Shape],
) -> PdfPage:
    page = document.new_page(*size)
    for box, color, line_width in shapes:
        if line_width is None:
            path = functions.FPDFPageObj_CreateNewRect(
                box.left,
                box.bottom,
                box.width,
                box.height,
            )
            functions.FPDFPageObj_SetFillColor(path, *color, 255)
            functions.FPDFPath_SetDrawMode(path, functions.FPDF_FILLMODE_WINDING, 0)
        else:
            is_across = box.width > box.height
            middle_x, middle_y = (
                (box.left + box.right) / 2,
                (box.bottom + box.top) / 2,
            )
            start = (box.left, middle_y) if is_across else (middle_x, box.bottom)
            end = (box.right, middle_y) if is_across else (middle_x, box.top)
            path = functions.FPDFPageObj_CreateNewPath(*start)
            functions.FPDFPath_LineTo(path, *end)
            functions.FPDFPageObj_SetStrokeColor(path, *color, 255)
            functions.FPDFPageObj_SetStrokeWidth(path, line_width)
            functions.FPDFPath_SetDrawMode(path, functions.FPDF_FILLMODE_NONE, 1)
        functions.FPDFPage_InsertObject(page, path)
    return page


def picture_of(page: PdfPage, scale: float = PIXELS_PER_POINT) -> Image.Image:
    return page.render(scale=scale).to_pil().convert("RGB")

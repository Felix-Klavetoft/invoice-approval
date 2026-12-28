from enum import Enum, auto
from math import ceil, floor
from typing import Any, NamedTuple
lazy from collections.abc import Iterable, Mapping, Sequence

from PIL import Image, ImageChops

from invoice_approval.reading.page_drawing import (
    FONT_FILES,
    PIXELS_PER_POINT,
    draw_glyph,
    draw_page,
    find_rules_and_fields,
    load_font,
    picture_of,
    read_glyphs,
)
from invoice_approval.reading.pdf_text import (
    functions,
    letters_of,
    pdfium,
)
lazy from invoice_approval.reading.page_drawing import Box, Glyph, PdfPage
lazy from invoice_approval.reading.pdf_text import Pages, PdfDocument

SAME_SHADE = 12
LEAST_CONTRAST = 96
SMALLEST_FONT = 5
LARGEST_PAGE = 1200
MOST_SHARED = 0.3


class Sight(Enum):
    TEXT_SHOWN = auto()
    TEXT_HIDDEN = auto()
    NOT_KNOWN = auto()


class Look(NamedTuple):
    pages: Pages
    sight: Sight


class Redrawing(NamedTuple):
    picture: Image.Image
    boxes: Mapping[int, Box]


def look_at(document: PdfDocument) -> Look:
    pages = letters_of(document)
    return Look(pages, _worst(_compare(page) for page in document))


def _worst(sights: Iterable[Sight]) -> Sight:
    found = set(sights)
    for sight in (Sight.TEXT_HIDDEN, Sight.NOT_KNOWN):
        if sight in found:
            return sight
    return Sight.TEXT_SHOWN


def _compare(page: PdfPage) -> Sight:
    if not _is_plain(page):
        return Sight.NOT_KNOWN
    glyphs = list(read_glyphs(page.get_textpage()))
    shapes = find_rules_and_fields(page)
    copy = pdfium.PdfDocument.new()
    size = page.get_size()
    names = {glyph.font_name for glyph in glyphs}
    likely_first = sorted(
        FONT_FILES,
        key=lambda file: (
            not any(name.endswith(file.stem.removesuffix("-Regular")) for name in names)
        ),
    )

    def redraw() -> Iterable[Redrawing]:
        for file in likely_first:
            font = load_font(copy, file)
            redrawn = draw_page(copy, size, shapes)
            boxes = {
                index: draw_glyph(redrawn, font, glyph)
                for index, glyph in enumerate(glyphs)
                if glyph.can_be_redrawn
            }
            yield Redrawing(picture_of(redrawn), boxes)

    background = picture_of(draw_page(copy, size, shapes))
    return _explain(glyphs, picture_of(page), background, redraw())


def _is_plain(page: PdfPage) -> bool:
    left, bottom, *_ = page.get_mediabox()
    return (
        max(page.get_size()) <= LARGEST_PAGE
        and (left, bottom) == (0, 0)
        and page.get_cropbox() == page.get_mediabox()
        and page.get_rotation() == 0
        and functions.FPDFPage_GetAnnotCount(page) == 0
    )


def _explain(
    glyphs: Sequence[Glyph],
    shown: Image.Image,
    background: Image.Image,
    redrawings: Iterable[Redrawing],
) -> Sight:
    left = dict(enumerate(glyphs))
    found: dict[int, Box] = {}
    for redrawing in redrawings:
        wrong = _difference(shown, redrawing.picture)
        for index, box in redrawing.boxes.items():
            if index in left and _is_empty(wrong, box):
                found[index] = box
                del left[index]
        if not left:
            break
    ink = _difference(shown, background)
    fonts = {glyphs[index].font for index in found if glyphs[index].text.isalnum()}
    shades = background.convert("L")
    sights = [_judge(glyphs[index], box, shades) for index, box in found.items()]
    all_redrawn = all(glyph.can_be_redrawn for glyph in glyphs)
    for glyph in left.values():
        shows_another = all_redrawn and glyph.font in fonts
        is_hidden = shows_another or _is_empty(ink, glyph.box)
        sights.append(Sight.TEXT_HIDDEN if is_hidden else Sight.NOT_KNOWN)
    if _has_letters_on_each_other(found.values()):
        sights.append(Sight.TEXT_HIDDEN)
    for box in found.values():
        ink.paste(0, _area(box, ink))
    if _greatest(ink) > SAME_SHADE:
        sights.append(Sight.NOT_KNOWN)
    return _worst(sights)


def _judge(glyph: Glyph, box: Box, background: Image.Image) -> Sight:
    area = left, upper, right, lower = _area(box, background)
    is_inside = (
        min(left, upper) >= 0
        and right <= background.width
        and lower <= background.height
    )
    if not is_inside or glyph.size < SMALLEST_FONT:
        return Sight.TEXT_HIDDEN
    darkest, lightest = _extremes(background.crop(area))
    if lightest - darkest > SAME_SHADE:
        return Sight.NOT_KNOWN
    _, shade = _extremes(Image.new("RGB", (1, 1), glyph.color).convert("L"))
    has_contrast = min(abs(shade - darkest), abs(shade - lightest)) >= LEAST_CONTRAST
    return Sight.TEXT_SHOWN if has_contrast else Sight.TEXT_HIDDEN


def _has_letters_on_each_other(boxes: Iterable[Box]) -> bool:
    ordered = sorted(boxes)
    for position, box in enumerate(ordered):
        for other in ordered[position + 1 :]:
            if other.left >= box.right:
                break
            width = min(box.right, other.right) - other.left
            height = min(box.top, other.top) - max(box.bottom, other.bottom)
            smallest = min(box.width * box.height, other.width * other.height)
            if height > 0 and width * height > MOST_SHARED * smallest:
                return True
    return False


def _area(box: Box, picture: Image.Image) -> tuple[int, int, int, int]:
    return (
        floor(box.left * PIXELS_PER_POINT) - 1,
        floor(picture.height - box.top * PIXELS_PER_POINT) - 1,
        ceil(box.right * PIXELS_PER_POINT) + 1,
        ceil(picture.height - box.bottom * PIXELS_PER_POINT) + 1,
    )


def _difference(one: Image.Image, other: Image.Image) -> Image.Image:
    red, green, blue = ImageChops.difference(one, other).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _is_empty(difference: Image.Image, box: Box) -> bool:
    return _greatest(difference.crop(_area(box, difference))) <= SAME_SHADE


def _greatest(difference: Image.Image) -> int:
    _, greatest = _extremes(difference)
    return greatest


def _extremes(picture: Image.Image) -> tuple[int, int]:
    extremes: Any = picture.getextrema()
    return extremes

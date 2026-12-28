from base64 import b64encode
from dataclasses import dataclass
from functools import partial
from io import BytesIO
lazy from collections.abc import Iterator

from PIL import ImageOps
lazy from PIL import Image

from invoice_approval.reading.page_drawing import picture_of
from invoice_approval.reading.pdf_text import run_within_limits
from invoice_approval.reading.reader import WhyNotRead
lazy from invoice_approval.reading.pdf_text import PdfDocument

PIXELS_PER_POINT = 2
LONGEST_SIDE = 1684
MAX_PICTURE_BYTES = 1_000_000
COLORS_OF_A_LARGE_PICTURE = 16
SHRINK_BY = 0.7


@dataclass(frozen=True)
class PageView:
    number: int
    page_count: int
    left: float
    bottom: float
    width: float
    height: float
    rotation: int
    image: str


def view_page(pdf: bytes, number: int) -> PageView | None:
    return run_within_limits(
        partial(_view, number=number),
        pdf,
        WhyNotRead.TOO_SLOW_TO_DRAW,
    )


def _view(document: PdfDocument, number: int) -> PageView | None:
    if number > len(document):
        return None
    document.init_forms()
    page = document[number - 1]
    left, bottom, *_ = page.get_bbox()
    width, height = page.get_size()
    scale = min(PIXELS_PER_POINT, LONGEST_SIDE / max(width, height))
    png = next(
        png
        for png in _ever_smaller(picture_of(page, scale))
        if len(png) <= MAX_PICTURE_BYTES
    )
    return PageView(
        number=number,
        page_count=len(document),
        left=round(left, 2),
        bottom=round(bottom, 2),
        width=round(width, 2),
        height=round(height, 2),
        rotation=page.get_rotation(),
        image=f"data:image/png;base64,{b64encode(png).decode()}",
    )


def _ever_smaller(picture: Image.Image) -> Iterator[bytes]:
    yield _png_of(picture)
    while True:
        yield _png_of(picture.quantize(COLORS_OF_A_LARGE_PICTURE))
        picture = ImageOps.scale(picture, SHRINK_BY)


def _png_of(picture: Image.Image) -> bytes:
    file = BytesIO()
    picture.save(file, "PNG")
    return file.getvalue()

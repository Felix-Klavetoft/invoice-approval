import os
from base64 import b64decode
from io import BytesIO
from typing import Any
lazy from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageOps, ImageStat
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from invoice_approval.reading import pdf_text
from invoice_approval.reading.page_view import (
    LONGEST_SIDE,
    MAX_PICTURE_BYTES,
    PageView,
    view_page,
)
from invoice_approval.reading.reader import NotReadError, WhyNotRead
from invoice_approval.sample_invoices import special_cases
lazy from tests.pdf_pages import Drawing, PdfCanvas

PREFIX = "data:image/{};base64,"
DARK = 100


def file_with(
    *drawings: Drawing,
    pagesize: tuple[float, float] = (600, 800),
    encrypt: str | None = None,
) -> bytes:
    file = BytesIO()
    canvas: Any = Canvas(file, pagesize, invariant=1, encrypt=encrypt)
    for draw in drawings:
        draw(canvas)
        canvas.showPage()
    canvas.save()
    return file.getvalue()


def black_box(canvas: PdfCanvas) -> None:
    canvas.rect(200, 500, 60, 20, stroke=0, fill=1)


def image_of(view: PageView | None, kind: str = "png") -> bytes:
    assert view is not None
    prefix = PREFIX.format(kind)
    assert view.image.startswith(prefix)
    return b64decode(view.image.removeprefix(prefix), validate=True)


def picture_in(view: PageView | None, kind: str = "png") -> Image.Image:
    return Image.open(BytesIO(image_of(view, kind)), formats=[kind])


def dark_area(picture: Image.Image) -> tuple[int, int, int, int] | None:
    white = Image.new("L", picture.size, 255)
    ink = ImageChops.subtract(white, picture.convert("L"), offset=DARK - 255)
    return ink.getbbox()


def test_a_page_is_shown_with_its_number_and_size() -> None:
    pdf = file_with(lambda _: None, black_box)

    view = view_page(pdf, 2)

    assert view == PageView(2, 2, 0, 0, 600, 800, 0, view.image if view else "")
    assert picture_in(view).size == (1200, 1600)
    assert dark_area(picture_in(view)) == (400, 560, 520, 600)
    assert dark_area(picture_in(view_page(pdf, 1))) is None
    assert view_page(pdf, 3) is None


def test_the_area_of_a_cropped_page_says_where_a_value_is_in_the_image() -> None:
    def cropped(canvas: PdfCanvas) -> None:
        canvas.setCropBox((100, 300, 500, 700))
        black_box(canvas)

    view = view_page(file_with(cropped), 1)

    assert view is not None
    assert (view.left, view.bottom, view.width, view.height) == (100, 300, 400, 400)
    picture = picture_in(view)
    scale = picture.width / view.width
    assert dark_area(picture) == (
        (200 - view.left) * scale,
        (view.bottom + view.height - 520) * scale,
        (260 - view.left) * scale,
        (view.bottom + view.height - 500) * scale,
    )


def test_a_turned_page_is_shown_as_a_person_sees_it() -> None:
    def turned(canvas: PdfCanvas) -> None:
        canvas.setPageSize((800, 600))
        canvas.setPageRotation(90)

    view = view_page(file_with(turned), 1)

    assert view is not None
    width, height = picture_in(view).size
    assert view.rotation == 90
    assert (view.width > view.height) == (width > height)


def test_what_is_written_in_a_form_field_is_in_the_image() -> None:
    def form(value: str) -> Drawing:
        return lambda canvas: canvas.acroForm.textfield(
            name="total",
            value=value,
            x=50,
            y=600,
            width=200,
            height=30,
        )

    filled, empty = (view_page(file_with(form(value)), 1) for value in ("99.00", ""))

    assert image_of(filled) != image_of(empty)


def test_a_huge_page_and_a_page_full_of_noise_give_images_within_the_limits() -> None:
    noise = Image.frombytes("RGB", (600, 800), os.urandom(600 * 800 * 3))

    def photo(canvas: PdfCanvas) -> None:
        canvas.drawImage(ImageReader(noise), 0, 0, 600, 800)

    huge = file_with(black_box, pagesize=(14_400, 7_200))
    views = {"png": view_page(huge, 1), "jpeg": view_page(file_with(photo), 1)}

    for kind, view in views.items():
        assert len(image_of(view, kind)) <= MAX_PICTURE_BYTES
        assert LONGEST_SIDE / 3 < max(picture_in(view, kind).size) <= LONGEST_SIDE + 1


INK = (400, 560, 520, 600)
PAPER = (400, 660, 520, 700)


def grainy_scan(paper: int, ink: int, *, letterhead: bool = False) -> Image.Image:
    scan = Image.new("RGB", (1200, 1600), (paper, paper, paper))
    if letterhead:
        colors = ImageOps.fit(Image.linear_gradient("L").rotate(90), (1000, 120))
        flat = Image.new("L", colors.size, 200)
        scan.paste(Image.merge("HSV", [colors, flat, flat]).convert("RGB"), (100, 40))
    scan.paste((ink, ink, ink), INK)
    return Image.merge(
        "RGB",
        [
            ImageChops.add(
                band,
                Image.effect_noise(scan.size, 8),
                offset=-128,
            )
            for band in scan.split()
        ],
    )


def contrast(picture: Image.Image) -> float:
    gray = picture.convert("L")
    ink, paper = (ImageStat.Stat(gray.crop(area)).mean[0] for area in (INK, PAPER))
    return paper - ink


@pytest.mark.parametrize(
    "scan",
    [
        grainy_scan(244, 15),
        grainy_scan(250, 200),
        grainy_scan(244, 90, letterhead=True),
    ],
    ids=["dark", "pale", "under a letterhead"],
)
def test_text_on_a_grainy_color_scan_keeps_its_contrast(
    scan: Image.Image,
) -> None:
    def draw(canvas: PdfCanvas) -> None:
        canvas.drawImage(ImageReader(scan), 0, 0, 600, 800)

    view = view_page(file_with(draw), 1)
    picture = picture_in(view, "jpeg")

    assert len(image_of(view, "jpeg")) <= MAX_PICTURE_BYTES
    assert picture.size == scan.size
    assert contrast(picture) == pytest.approx(contrast(scan), rel=0.05)


@pytest.mark.parametrize(
    ("pdf", "why"),
    [
        (b"%PDF-" + b"x" * pdf_text.MAX_BYTES, WhyNotRead.FILE_TOO_LARGE),
        (file_with(black_box)[:300], WhyNotRead.NOT_A_PDF),
        (file_with(black_box, encrypt="made up"), WhyNotRead.NEEDS_PASSWORD),
        (file_with(*[black_box] * 50), WhyNotRead.TOO_MANY_PAGES),
    ],
    ids=["too large", "broken", "encrypted", "50 pages"],
)
def test_a_file_that_cannot_be_drawn_says_why(pdf: bytes, why: WhyNotRead) -> None:
    with pytest.raises(NotReadError) as stopped:
        view_page(pdf, 1)

    assert stopped.value.why is why


def test_a_page_with_its_crop_box_outside_it_says_that_it_shows_nothing() -> None:
    def cropped(canvas: PdfCanvas) -> None:
        canvas.setCropBox((1000, 1000, 1200, 1200))
        black_box(canvas)

    with pytest.raises(NotReadError) as stopped:
        view_page(file_with(cropped), 1)

    assert "The file says that the page has no area to show." in str(stopped.value)


def test_a_page_that_takes_too_long_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pdf_text, "MAX_SECONDS", 0)

    with pytest.raises(NotReadError) as stopped:
        view_page(file_with(black_box), 1)

    assert stopped.value.why is WhyNotRead.TOO_SLOW_TO_DRAW


def test_a_page_that_unpacks_to_too_much_is_given_up(tmp_path: Path) -> None:
    special_cases.main([str(tmp_path / "special")])
    huge = (tmp_path / "special" / "invoices" / "huge.pdf").read_bytes()

    with pytest.raises(NotReadError) as stopped:
        view_page(huge, 1)

    assert stopped.value.why is WhyNotRead.TOO_MUCH_MEMORY

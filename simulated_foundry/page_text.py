from dataclasses import dataclass
from itertools import groupby
lazy from collections.abc import Iterable
lazy from datetime import date
lazy from decimal import Decimal

from reportlab.lib.pagesizes import A4

lazy from invoice_approval.sample_invoices.answers import Place, Shown

type Json = dict[str, object]
type AnyShown = Shown[str] | Shown[int] | Shown[date] | Shown[Decimal]

PAGE_WIDTH, PAGE_HEIGHT = A4
POINTS_PER_INCH = 72
BETWEEN_LINES = "\n\n"
PAGE_BREAK = "\n\n<!-- PageBreak -->\n\n"


@dataclass(frozen=True)
class Spot:
    text: str
    source: str
    offset: int

    @property
    def span(self) -> Json:
        return {"offset": self.offset, "length": len(self.text)}


@dataclass(frozen=True)
class PageText:
    markdown: str
    pages: list[Json]
    spots: dict[Place, Spot]


def lay_out(shown: Iterable[AnyShown]) -> PageText:
    texts = {each.place: each.text for each in shown}
    markdown = ""
    pages: list[Json] = []
    spots: dict[Place, Spot] = {}
    for page, places in groupby(sorted(texts, key=_reading_order), lambda at: at.page):
        if pages:
            markdown += PAGE_BREAK
        page_start = len(markdown)
        lines: list[Json] = []
        for place in places:
            if lines:
                markdown += BETWEEN_LINES
            spot = Spot(texts[place], _source(place), len(markdown))
            spots[place] = spot
            markdown += spot.text
            lines.append(
                {"content": spot.text, "source": spot.source, "span": spot.span},
            )
        span = {"offset": page_start, "length": len(markdown) - page_start}
        pages.append(
            {
                "pageNumber": page,
                "angle": 0,
                "width": round(PAGE_WIDTH / POINTS_PER_INCH, 4),
                "height": round(PAGE_HEIGHT / POINTS_PER_INCH, 4),
                "spans": [span],
                "lines": lines,
            },
        )
    return PageText(markdown, pages, spots)


def _reading_order(place: Place) -> tuple[int, float, float]:
    return place.page, -place.top, place.left


def _source(place: Place) -> str:
    top, bottom = PAGE_HEIGHT - place.top, PAGE_HEIGHT - place.bottom
    clockwise_from_upper_left = (
        (place.left, top),
        (place.right, top),
        (place.right, bottom),
        (place.left, bottom),
    )
    numbers = ",".join(
        f"{points / POINTS_PER_INCH:.4f}"
        for corner in clockwise_from_upper_left
        for points in corner
    )
    return f"D({place.page},{numbers})"

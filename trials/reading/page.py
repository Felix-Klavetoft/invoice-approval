import re
from decimal import Decimal
from itertools import pairwise
from typing import NamedTuple
lazy from collections.abc import Iterable

GAP = 6
SIGNS = {"€": "EUR", "£": "GBP", "$": "USD"}
AMOUNT = re.compile(r"\d[\d,]*\.\d{2}(?![\d.,]*\d)")
TAX_LABEL = re.compile(r"\b(?:vat|tax)\b", re.IGNORECASE)
TOTAL_LABEL = re.compile(r"\btotal\b", re.IGNORECASE)


class Segment(NamedTuple):
    text: str
    left: float
    top: float
    right: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


type Row = list[Segment]


class Place(NamedTuple):
    row: int
    text: str


def into_rows(segments: Iterable[Segment]) -> list[Row]:
    rows: list[Row] = []
    for segment in sorted(segments, key=lambda each: each.middle):
        if rows and segment.top < rows[-1][0].middle < segment.bottom:
            rows[-1].append(segment)
        else:
            rows.append([segment])
    return [sorted(row, key=lambda each: each.left) for row in rows]


def join_letters(letters: Iterable[Segment]) -> list[Segment]:
    segments: list[Segment] = []
    for row in into_rows(letters):
        starts = [0]
        starts += [
            number
            for number, (one, following) in enumerate(pairwise(row), 1)
            if following.left - one.right > GAP
        ]
        for start, end in pairwise([*starts, len(row)]):
            piece = row[start:end]
            segments.append(
                Segment(
                    "".join(letter.text for letter in piece).strip(),
                    piece[0].left,
                    min(letter.top for letter in piece),
                    piece[-1].right,
                    max(letter.bottom for letter in piece),
                ),
            )
    return segments


def row_text(row: Row) -> str:
    return " | ".join(segment.text for segment in row)


def holds(text: str, printed: str) -> bool:
    before = r"(?<![\w.,])" if printed[:1].isalnum() else ""
    after = r"(?!\w|[.,]\d)" if printed[-1:].isalnum() else ""
    pattern = f"{before}{re.escape(printed)}{after}"
    return bool(printed) and re.search(pattern, text) is not None


def read_amount(text: str) -> Decimal | None:
    amounts = AMOUNT.findall(text)
    return Decimal(amounts[-1].replace(",", "")) if amounts else None


def find_currency(code: str, rows: list[Row]) -> list[Place]:
    printed = [code, *(sign for sign, meaning in SIGNS.items() if meaning == code)]
    return [
        Place(number, text)
        for number, row in enumerate(rows, 1)
        for text in printed
        if holds(row_text(row), text)
    ]


def find_tax(total_tax: Decimal, rows: list[Row]) -> list[Place]:
    found = [
        (Place(number, row_text(row)), read_amount(row[-1].text))
        for number, row in enumerate(rows, 1)
        if TAX_LABEL.search(row[0].text)
    ]
    whole = [place for place, amount in found if amount == total_tax]
    if whole:
        return whole
    parts = [
        (place, amount)
        for place, amount in found
        if amount and not TOTAL_LABEL.search(place.text)
    ]
    if sum(amount for _, amount in parts) != total_tax:
        return []
    return [place for place, _ in parts]

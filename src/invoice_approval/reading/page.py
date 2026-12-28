import unicodedata
from dataclasses import dataclass
from functools import cached_property
lazy from collections.abc import Collection, Iterable, Iterator

from invoice_approval.reading.pdf_text import Letter
from invoice_approval.reading.reader import Place, Source
lazy from invoice_approval.reading.pdf_text import Pages

SPACE_GAP = 0.15
COLUMN_GAP = 1.0
NEAR = 1.5
SOFT_HYPHEN = "\N{SOFT HYPHEN}"


@dataclass(frozen=True)
class Segment:
    letters: tuple[Letter, ...]
    page: int
    row: int

    @cached_property
    def text(self) -> str:
        return "".join(letter.text for letter in self.letters)

    @cached_property
    def place(self) -> Place:
        return Place(
            self.page,
            round(min(letter.left for letter in self.letters), 2),
            round(min(letter.bottom for letter in self.letters), 2),
            round(max(letter.right for letter in self.letters), 2),
            round(max(letter.top for letter in self.letters), 2),
        )

    def source(self, start: int = 0, end: int | None = None) -> Source:
        part = Segment(self.letters[start:end], self.page, self.row)
        return Source(part.text, part.place)

    def overlap(self, other: Segment) -> float:
        left = max(self.place.left, other.place.left)
        return min(self.place.right, other.place.right) - left


type Row = tuple[Segment, ...]


@dataclass(frozen=True)
class Document:
    rows: tuple[Row, ...]

    @property
    def segments(self) -> Iterator[Segment]:
        return (segment for row in self.rows for segment in row)

    def number_rows(self, numbers: Iterable[int], joined: Collection[int] = ()) -> str:
        texts: list[str] = []
        before: list[str] = []
        for number in numbers:
            before += [segment.text for segment in self.rows[number - 1]]
            if number not in joined:
                texts.append(f"{number}: {' | '.join(before)}")
                before = []
        return "\n".join(texts)

    def left_of(self, segment: Segment) -> Segment | None:
        row = self.rows[segment.row - 1]
        position = row.index(segment)
        return row[position - 1] if position else None

    def above(self, segment: Segment) -> Segment | None:
        place = segment.place
        limit = place.top + NEAR * (place.top - place.bottom)
        for row in reversed(self.rows[: segment.row - 1]):
            near = [other for other in row if other.place.bottom <= limit]
            if not near or row[0].page != segment.page:
                return None
            for other in near:
                if other.overlap(segment) > 0:
                    return other
        return None


def lay_out(pages: Pages) -> Document:
    rows: list[Row] = []
    for number, letters in enumerate(pages, 1):
        for line in _into_lines(filter(None, map(_clean, letters))):
            position = len(rows) + 1
            if row := tuple(Segment(each, number, position) for each in _split(line)):
                rows.append(row)
    return Document(tuple(rows))


def _clean(letter: Letter) -> Letter | None:
    text = " " if letter.text.isspace() else letter.text.replace(SOFT_HYPHEN, "-")
    return (
        None
        if unicodedata.category(text).startswith("C")
        else letter._replace(text=text)
    )


def _middle(letter: Letter) -> float:
    return (letter.bottom + letter.top) / 2


def _into_lines(letters: Iterable[Letter]) -> list[list[Letter]]:
    lines: list[list[Letter]] = []
    for letter in sorted(letters, key=_middle, reverse=True):
        if lines and letter.bottom < _middle(lines[-1][0]) < letter.top:
            lines[-1].append(letter)
        else:
            lines.append([letter])
    return [sorted(line, key=lambda each: each.left) for line in lines]


def _split(line: Iterable[Letter]) -> Iterator[tuple[Letter, ...]]:
    segment: list[Letter] = []
    after_space = False
    for letter in line:
        if letter.text == " ":
            after_space = True
            continue
        if segment:
            last = segment[-1]
            gap = letter.left - last.right
            height = max(last.top - last.bottom, letter.top - letter.bottom)
            if gap > COLUMN_GAP * height and letter.text != ":":
                yield tuple(segment)
                segment = []
            elif after_space or gap > SPACE_GAP * height:
                segment.append(
                    Letter(" ", last.right, last.bottom, letter.left, last.top),
                )
        segment.append(letter)
        after_space = False
    if segment:
        yield tuple(segment)

import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from trials.reading.ask import Asked
from trials.reading.extract import ROWS, drawn_rows
from trials.reading.invoices import INVOICES, Invoice
from trials.reading.page import Row, find_currency, holds, row_text
from trials.reading.reading import (
    Reading,
    Value,
    as_currency,
    as_date,
    as_decimal,
    read_answer,
)
from trials.reading.tools import CASES, read_calls

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

NOTHING = Reading(
    supplier=None,
    invoice_number=None,
    order_number=None,
    invoice_date=None,
    currency=None,
    items=[],
    taxes=[],
    total=None,
)
HEADER = f"{'field':<16}{'value right':>13}{'text in row':>13}{'right row':>13}"


class Mark(NamedTuple):
    field: str
    is_right: bool
    is_in_row: bool
    is_right_row: bool

    @property
    def passes(self) -> bool:
        return self.is_right and self.is_in_row and self.is_right_row


def is_in_row(text: str, number: int, rows: list[Row]) -> bool:
    return 0 < number <= len(rows) and holds(row_text(rows[number - 1]), text)


def drawn_in(invoice: Invoice, field: str) -> list[int]:
    texts = {each.text for each in invoice.layout.draw(invoice) if each.field == field}
    return [
        number
        for number, row in enumerate(drawn_rows(invoice), 1)
        if texts & {segment.text for segment in row}
    ]


def mark_value(
    field: str,
    value: Value | None,
    right: Callable[[str], bool],
    places: list[int],
    rows: list[Row],
) -> Mark:
    if value is None:
        return Mark(field, is_right=False, is_in_row=False, is_right_row=False)
    return Mark(
        field,
        right(value.text),
        is_in_row(value.text, value.row, rows),
        value.row in places,
    )


def mark_header(invoice: Invoice, reading: Reading, rows: list[Row]) -> list[Mark]:
    checks: dict[str, tuple[Value | None, Callable[[str], bool]]] = {
        "supplier": (reading.supplier, lambda text: text == invoice.supplier),
        "invoice_number": (
            reading.invoice_number,
            lambda text: text == invoice.number,
        ),
        "order_number": (reading.order_number, lambda text: text == invoice.order),
        "invoice_date": (
            reading.invoice_date,
            lambda text: as_date(text) == invoice.issued,
        ),
        "currency": (
            reading.currency,
            lambda text: as_currency(text) == invoice.currency,
        ),
        "total": (reading.total, lambda text: as_decimal(text) == invoice.total),
    }
    currency_rows = [place.row for place in find_currency(invoice.currency, rows)]
    return [
        mark_value(
            field,
            value,
            right,
            currency_rows if field == "currency" else drawn_in(invoice, field),
            rows,
        )
        for field, (value, right) in checks.items()
    ]


def mark_tax(invoice: Invoice, reading: Reading, rows: list[Row]) -> Mark:
    amounts = [as_decimal(tax.text) for tax in reading.taxes]
    return Mark(
        "tax",
        sorted(amount or Decimal() for amount in amounts)
        == sorted(tax.amount for tax in invoice.taxes),
        bool(reading.taxes)
        and all(is_in_row(tax.text, tax.row, rows) for tax in reading.taxes),
        sorted(tax.row for tax in reading.taxes) == drawn_in(invoice, "tax"),
    )


def mark_items(invoice: Invoice, reading: Reading, rows: list[Row]) -> list[Mark]:
    places = drawn_in(invoice, "item")
    marks: list[Mark] = []
    for number, item in enumerate(invoice.items):
        read = reading.items[number] if number < len(reading.items) else None
        cells = (
            [read.description, read.quantity, read.unit_price, read.amount]
            if read
            else []
        )
        marks.append(
            Mark(
                "item",
                read is not None
                and len(reading.items) == len(invoice.items)
                and read.description == item.description
                and as_decimal(read.quantity) == int(item.quantity)
                and as_decimal(read.unit_price) == item.unit_price
                and as_decimal(read.amount) == item.amount,
                read is not None
                and all(is_in_row(cell, read.row, rows) for cell in cells),
                read is not None and read.row == places[number],
            ),
        )
    return marks


def share(count: int, whole: int) -> str:
    return f"{count} of {whole}"


def describe(asked: Asked) -> str:
    return f"  {asked.name}, round {asked.round}: "


def score_readings(answers: list[Asked], pages: dict[str, list[Row]]) -> Iterable[str]:
    read = [(asked, read_answer(asked.content)) for asked in answers]
    yield f"reading, {len(answers)} answers"
    followed = sum(answer.follows_format for _, answer in read)
    usable = sum(answer.reading is not None for _, answer in read)
    yield f"follows the format: {share(followed, len(read))}"
    yield f"follows it without the code fence: {share(usable, len(read))}"
    whole: Counter[str] = Counter()
    right: Counter[str] = Counter()
    in_row: Counter[str] = Counter()
    right_row: Counter[str] = Counter()
    notes: list[str] = []
    fully_right = wrong_but_printed = 0
    for asked, answer in read:
        invoice, rows = INVOICES[asked.name], pages[asked.name]
        reading = answer.reading or NOTHING
        if answer.reading is None:
            notes.append(f"{describe(asked)}no usable answer, {asked.finish_reason}")
        marks = [
            *mark_header(invoice, reading, rows),
            mark_tax(invoice, reading, rows),
            *mark_items(invoice, reading, rows),
        ]
        fully_right += all(mark.passes for mark in marks)
        for mark in marks:
            whole[mark.field] += 1
            right[mark.field] += mark.is_right
            in_row[mark.field] += mark.is_in_row
            right_row[mark.field] += mark.is_right_row
            wrong_but_printed += mark.is_in_row and not mark.is_right
            if answer.reading and not mark.passes:
                given = (
                    reading.items
                    if mark.field == "item"
                    else reading.taxes
                    if mark.field == "tax"
                    else getattr(reading, mark.field)
                )
                notes.append(
                    f"{describe(asked)}{mark.field}, value right {mark.is_right}, "
                    f"text in row {mark.is_in_row}, right row {mark.is_right_row}, "
                    f"read {given}",
                )
    yield f"every value right and in its right row: {share(fully_right, len(read))}"
    yield HEADER
    for field, count in whole.items():
        yield (
            f"{field:<16}{share(right[field], count):>13}"
            f"{share(in_row[field], count):>13}{share(right_row[field], count):>13}"
        )
    yield f"wrong values whose text is in the named row: {wrong_but_printed}"
    yield "what was not right:" if notes else "nothing was wrong"
    yield from notes


def score_calls(answers: list[Asked]) -> Iterable[str]:
    cases = {case.question: case.calls for case in CASES}
    notes: list[str] = []
    names = arguments = 0
    for asked in answers:
        wanted, given = cases[asked.name], read_calls(asked.content)
        has_names = given is not None and [call.name for call in given] == [
            call.name for call in wanted
        ]
        names += has_names
        arguments += given == wanted
        if given != wanted:
            notes.append(f"{describe(asked)}{asked.content!r}")
    yield f"tool calls, {len(answers)} answers"
    yield f"right tool, or none when none fits: {share(names, len(answers))}"
    yield f"right tool and right arguments: {share(arguments, len(answers))}"
    yield "what was not right:" if notes else "nothing was wrong"
    yield from notes


def score_sizes(kind: str, answers: list[Asked]) -> str:
    seconds = sorted(asked.seconds for asked in answers)
    return (
        f"{kind}: {seconds[0]} to {seconds[-1]} seconds, at most "
        f"{max(asked.prompt_tokens for asked in answers)} tokens in and "
        f"{max(asked.completion_tokens for asked in answers)} out"
    )


def report(answers: list[Asked], pages: dict[str, list[Row]]) -> Iterable[str]:
    kinds = {
        kind: [asked for asked in answers if asked.kind == kind]
        for kind in ("field", "reading", "tool")
    }
    yield "requests with one more field"
    for asked in kinds["field"]:
        yield f"  {asked.name}: {asked.status}, {asked.content!r}"
    yield ""
    yield from score_readings(kinds["reading"], pages)
    yield ""
    yield from score_calls(kinds["tool"])
    yield ""
    yield score_sizes("reading", kinds["reading"])
    yield score_sizes("tool call", kinds["tool"])


def main() -> None:
    folder = Path(sys.argv[1])
    lines = (folder / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    answers = [Asked.model_validate_json(line) for line in lines]
    pages = ROWS.validate_json((folder / "rows.json").read_bytes())
    sys.stdout.write("\n".join(report(answers, pages)) + "\n")


if __name__ == "__main__":
    main()

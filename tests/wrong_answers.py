import json
import re
from itertools import combinations, permutations
from typing import Any
lazy from collections.abc import Iterator

from invoice_approval.reading.header import read_printed
from invoice_approval.reading.local_reader import compare
from invoice_approval.reading.model_answer import ModelAnswer
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.reader import Found
from tests.gateway_stand_in import Request, right_content
lazy from invoice_approval.reading.page import Document
lazy from invoice_approval.reading.reader import (
    Companies,
    InvoiceReading,
    LineItem,
    Value,
)
lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers

type Answer = dict[str, Any]

FIELDS = (
    "supplier",
    "invoice_number",
    "order_number",
    "invoice_date",
    "currency",
    "total",
)
CELLS = ("description", "quantity", "unit_price", "amount")


def printed_texts(document: Document) -> list[Answer]:
    return [
        {"text": segment.text[start:], "row": segment.row}
        for segment in document.segments
        for start in [0, *(each.end() for each in re.finditer(r"[ :#]+", segment.text))]
        if segment.text[start:]
    ]


def wrong_headers(document: Document, right: Answer) -> Iterator[Answer]:
    taxes = right["taxes"]
    for copied in printed_texts(document):
        yield from (right | {"items": [], field: copied} for field in FIELDS)
        yield right | {"items": [], "taxes": [copied]}
        yield right | {"items": [], "taxes": [*taxes, copied]}
    for tax in taxes:
        yield right | {"items": [], "taxes": [each for each in taxes if each != tax]}


def wrong_items(document: Document, right: Answer) -> Iterator[Answer]:
    items: list[Answer] = right["items"]
    for position, item in enumerate(items):
        yield right | {"items": items[:position] + items[position + 1 :]}
        for first, second in permutations(CELLS, 2):
            changed = list(items)
            changed[position] = item | {first: item[second]}
            yield right | {"items": changed}
    for one, other in combinations(range(len(items)), 2):
        for cell in CELLS:
            swapped = list(items)
            swapped[one] = items[one] | {cell: items[other][cell]}
            swapped[other] = items[other] | {cell: items[one][cell]}
            yield right | {"items": swapped}
    yield right | {"items": items[::-1]}
    for row in document.rows:
        texts = [segment.text for segment in row]
        for shift in range(len(texts)):
            cells = [*texts[shift:], *texts[:shift], "", "", ""][: len(CELLS)]
            added = {"row": row[0].row, **dict(zip(CELLS, cells, strict=True))}
            yield right | {"items": [*items, added]}


def _found(holder: InvoiceReading | LineItem, name: str) -> object:
    value: Value[object] = getattr(holder, name)
    return value.value if isinstance(value, Found) else None


def values_that_are_wrong(reading: InvoiceReading, shown: InvoiceAnswers) -> list[str]:
    fields = ("supplier", "invoice_number", "order_number", "date", "currency")
    wrong = [
        f"{field}: {value}"
        for field in (*fields, "tax", "total")
        for value in [_found(reading, field)]
        if value is not None and value != getattr(shown, field).value
    ]
    if len(reading.lines) < len(shown.lines):
        wrong.append("a line has gone")
    for position, line in enumerate(reading.lines):
        right = shown.lines[position] if position < len(shown.lines) else None
        wrong += [
            f"line {position + 1} {cell}: {value}"
            for cell in CELLS
            for value in [_found(line, cell)]
            if value is not None
            and (right is None or value != getattr(right, cell).value)
        ]
    return wrong


def try_wrong_answers(
    pdf: bytes,
    companies: Companies,
    shown: InvoiceAnswers,
) -> tuple[int, list[str]]:
    document = lay_out(read_letters(pdf))
    printed = read_printed(document, companies)
    every_row = range(1, len(document.rows) + 1)
    text = document.number_rows(every_row, printed.tables.name_rows)
    request = Request("", None, {"messages": [{}, {"content": text}]})
    right = json.loads(right_content(shown, request))
    tried = 0
    wrong: list[str] = []
    for make in (wrong_headers, wrong_items):
        for answer in make(document, right):
            model_answer = ModelAnswer.model_validate_json(json.dumps(answer))
            wrong += values_that_are_wrong(compare(model_answer, printed), shown)
            tried += 1
    return tried, wrong

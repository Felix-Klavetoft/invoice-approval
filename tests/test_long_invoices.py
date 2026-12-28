import json
import time
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any
lazy from collections.abc import Callable

import pytest
from pydantic import SecretStr

from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.local_reader import LocalReader
from invoice_approval.reading.reader import (
    Companies,
    Found,
    LineItem,
    Missing,
    NextStep,
    NotReadError,
    WhyMissing,
    WhyNotRead,
)
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line, Supplier
from invoice_approval.sample_invoices.sheet import Font, Point, Sheet, Style
from tests.gateway_stand_in import (
    EMPTY_ANSWER,
    KEY,
    Reply,
    Request,
    completion,
    gateway_stand_in,
    refusal,
    right_answer,
    right_part,
)
from tests.wrong_answers import values_that_are_wrong
lazy from invoice_approval.reading.reader import InvoiceReading
lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers

SUPPLIER = Supplier(
    number="S-1",
    name="Brimvane Tools Ltd",
    street="1 Heron Quay",
    town="ZZ-10000 Norvale",
    email="accounts@brimvane.example",
    bank_account="ZZ00123456789012345678",
)
MOST_LINES = 100
LEFT_OUT = Missing(WhyMissing.NOT_ANSWERED)

type Answer = dict[str, Any]
type Change = Callable[[Answer], Reply]


def draw(layout: str, line_count: int) -> tuple[bytes, InvoiceAnswers]:
    invoice = Invoice(
        supplier=SUPPLIER,
        number="BR26-3001",
        order_number="PO-45001",
        date=date(2026, 3, 14),
        due_date=date(2026, 4, 13),
        currency="EUR",
        lines=tuple(
            Line(f"ABC-{number}", f"Steel shelf, {number} cm", 2, Decimal("3.40"))
            for number in range(101, 101 + line_count)
        ),
        tax_percent=20,
    )
    sheet = Sheet()
    shown = DEVELOPMENT_LAYOUTS[layout](sheet, invoice)
    return sheet.finish(), shown


def read(
    pdf: bytes,
    reply: Callable[[Request], Reply],
    seconds: float = 30,
) -> tuple[InvoiceReading | WhyNotRead, list[Request]]:
    with gateway_stand_in(reply) as stand_in:
        settings = GatewaySettings(
            url=stand_in.url,
            key=SecretStr(KEY),
            seconds=seconds,
        )
        companies = Companies((BUYER.name,), (SUPPLIER.name,))
        try:
            reading = LocalReader(Gateway(settings)).read(pdf, companies)
        except NotReadError as error:
            return error.why, stand_in.requests
        return reading, stand_in.requests


def cells_of(line: LineItem) -> tuple[object, ...]:
    return tuple(
        cell.value if isinstance(cell, Found) else cell
        for cell in (line.description, line.quantity, line.unit_price, line.amount)
    )


@pytest.mark.parametrize("layout", DEVELOPMENT_LAYOUTS)
@pytest.mark.parametrize(
    ("line_count", "questions"),
    [(10, 1), (11, 3), (17, 3), (40, 5), (MOST_LINES, 11)],
)
def test_every_line_of_a_long_invoice_is_read_in_the_order_of_the_page(
    layout: str,
    line_count: int,
    questions: int,
) -> None:
    pdf, shown = draw(layout, line_count)

    reading, requests = read(
        pdf,
        lambda request: completion(json.dumps(right_part(shown, request))),
    )

    assert not isinstance(reading, WhyNotRead)
    assert [cells_of(line) for line in reading.lines] == [
        (f"Steel shelf, {number} cm", Decimal(2), Decimal("3.40"), Decimal("6.80"))
        for number in range(101, 101 + line_count)
    ]
    header = (
        reading.supplier,
        reading.invoice_number,
        reading.order_number,
        reading.date,
        reading.currency,
        reading.tax,
        reading.total,
    )
    assert [value.value for value in header if isinstance(value, Found)] == [
        SUPPLIER.name,
        "BR26-3001",
        "PO-45001",
        date(2026, 3, 14),
        "EUR",
        line_count * Decimal("1.36"),
        line_count * Decimal("8.16"),
    ]
    assert len(requests) == questions
    texts = [text for request in requests for text in request.rows.values()]
    for line in shown.lines:
        assert sum(line.description.text in text.split(" | ") for text in texts) == 1


def test_an_invoice_with_more_lines_than_allowed_goes_to_a_person_unasked() -> None:
    pdf, _ = draw("classic", MOST_LINES + 1)

    why, requests = read(pdf, lambda _: completion("{}"))

    assert why is WhyNotRead.TOO_MANY_LINES
    assert why.next_step is NextStep.SEND_TO_PERSON
    assert not requests


def answer_with(items: list[Answer]) -> Reply:
    return completion(json.dumps({"items": items}))


def name_the_row(row: int) -> Change:
    return lambda answer: answer_with(
        [answer["items"][0] | {"row": row}, *answer["items"][1:]],
    )


def put_the_last_line_in_the_first_row(answer: Answer) -> Reply:
    [first, *_, last] = answer["items"]
    return answer_with([*answer["items"][:-1], last | {"row": first["row"]}])


WRONG_ROWS: dict[str, Change] = {
    "two lines in one row": put_the_last_line_in_the_first_row,
    "a row of the part before": name_the_row(11),
    "the row of the headings": name_the_row(28),
    "a row that is not there": name_the_row(999),
}
BAD_PARTS: dict[str, tuple[Change, WhyNotRead]] = {
    "a part that is cut off": (
        lambda answer: completion(json.dumps(answer), "length"),
        WhyNotRead.ANSWER_CUT_OFF,
    ),
    "a part that is cut off without saying so": (
        lambda answer: completion(json.dumps(answer)[:-20]),
        WhyNotRead.ANSWER_NOT_IN_FORMAT,
    ),
    "a key that was not asked for": (
        lambda answer: completion(json.dumps(answer | {"total": None})),
        WhyNotRead.ANSWER_NOT_IN_FORMAT,
    ),
    "a gateway that is full": (
        lambda _: refusal(503, "platform_full"),
        WhyNotRead.GATEWAY_FAILED,
    ),
}


def change_the_third(
    shown: InvoiceAnswers,
    change: Change,
) -> Callable[[Request], Reply]:
    asked = iter(range(1, MOST_LINES))
    return lambda request: (
        change(right_part(shown, request))
        if next(asked) == 3
        else completion(json.dumps(right_part(shown, request)))
    )


@pytest.mark.parametrize("bad_part", BAD_PARTS)
def test_one_bad_part_leaves_the_invoice_unread_and_asks_no_more(
    bad_part: str,
) -> None:
    change, expected = BAD_PARTS[bad_part]
    pdf, shown = draw("classic", 40)

    why, requests = read(pdf, change_the_third(shown, change))

    assert why is expected
    assert len(requests) == 3


@pytest.mark.parametrize("wrong_row", WRONG_ROWS)
def test_the_page_decides_the_row_of_a_line_and_not_the_answer(wrong_row: str) -> None:
    pdf, shown = draw("classic", 40)

    right, _ = read(pdf, lambda request: right_answer(shown, request))
    reading, _ = read(pdf, change_the_third(shown, WRONG_ROWS[wrong_row]))

    assert reading == right


def test_a_line_that_a_part_gives_twice_leaves_a_line_without_a_source() -> None:
    pdf, shown = draw("classic", 40)

    reading, _ = read(
        pdf,
        change_the_third(
            shown,
            lambda answer: answer_with([*answer["items"], answer["items"][-1]]),
        ),
    )

    assert not isinstance(reading, WhyNotRead)
    assert values_that_are_wrong(reading, shown) == []
    assert len(reading.lines) == 41
    assert cells_of(reading.lines[-1]) == (Missing(WhyMissing.NO_SOURCE),) * 4


def test_a_line_that_a_part_leaves_out_stays_as_a_missing_line() -> None:
    pdf, shown = draw("classic", 40)
    without_one = replace(shown, lines=shown.lines[:24] + shown.lines[25:])

    reading, _ = read(
        pdf,
        lambda request: completion(json.dumps(right_part(without_one, request))),
    )

    assert not isinstance(reading, WhyNotRead)
    assert len(reading.lines) == 40
    left_out = [
        position
        for position, line in enumerate(reading.lines)
        if cells_of(line) == (LEFT_OUT,) * 4
    ]
    assert left_out == [24]


def test_a_last_row_that_is_not_known_as_a_line_is_asked_about_as_one() -> None:
    sheet = Sheet()
    rows = [
        ("Description", "Qty", "Unit price", "Amount"),
        *((f"Panel {number}", "1", "10.00", "10.00") for number in range(11)),
        ("Delivery", "", "", "Included"),
        ("Tax 10%", "", "", "11.00"),
        ("Total", "", "", "USD 121.00"),
    ]
    for position, cells in enumerate(rows):
        for left, text in zip((50, 270, 350, 455), cells, strict=True):
            sheet.text(text, Point(left, 750 - 20 * position), Style(Font.SANS, 10))

    def reply(request: Request) -> Reply:
        items = [
            {
                "row": number,
                "description": text.split(" | ")[0],
                "quantity": "1" if text.startswith("Panel") else "",
                "unit_price": "10.00" if text.startswith("Panel") else "",
                "amount": text.split(" | ")[-1],
            }
            for number, text in request.rows.items()
            if text.startswith(("Panel", "Delivery"))
        ]
        is_header = '"items"' not in request.instructions
        header = {key: EMPTY_ANSWER[key] for key in EMPTY_ANSWER if key != "items"}
        return completion(json.dumps(header if is_header else {"items": items}))

    reading, _ = read(sheet.finish(), reply)

    assert not isinstance(reading, WhyNotRead)
    assert len(reading.lines) == 12
    assert cells_of(reading.lines[-1]) == (Missing(WhyMissing.NO_SOURCE),) * 4


def test_all_parts_share_one_time_limit() -> None:
    pdf, shown = draw("classic", MOST_LINES)

    def reply(request: Request) -> Reply:
        time.sleep(0.3)
        return completion(json.dumps(right_part(shown, request)))

    why, requests = read(pdf, reply, seconds=1)

    assert why is WhyNotRead.GATEWAY_SLOW
    assert 1 < len(requests) < 5

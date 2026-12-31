from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import cycle
from typing import NamedTuple, override
from unittest.mock import patch
lazy from collections.abc import Iterable, Mapping

import pytest
from pydantic import SecretStr

from invoice_approval.approval import NOTHING_READ
from invoice_approval.reading import pdf_text
from invoice_approval.reading.document_check import check_document
from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.known_text import OwnCompany, find_other_texts
from invoice_approval.reading.local_reader import LocalReader
from invoice_approval.reading.reader import Companies
from invoice_approval.rules import Reason, find_unknown_texts
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS
from invoice_approval.sample_invoices.model import (
    BUYER,
    Invoice,
    Line,
    PurchaseOrder,
    Supplier,
)
from invoice_approval.sample_invoices.reading_report.decision import Register
from invoice_approval.sample_invoices.sheet import Font, Point, Sheet, Style
from tests.gateway_stand_in import KEY, gateway_stand_in, right_answer
lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers, Place

SUPPLIER = Supplier(
    number="S-1",
    name="Pellandry Tools Ltd",
    street="3 Heron Quay",
    town="ZZ-10001 Norvale",
    email="accounts@pellandry.example",
    bank_account="ZZ00123456789012345678",
)
INVOICE = Invoice(
    supplier=SUPPLIER,
    number="PE26-3007",
    order_number="PO-45007",
    date=date(2026, 3, 16),
    due_date=date(2026, 4, 15),
    currency="EUR",
    lines=(
        Line("LMP-101", "Desk lamp, white", 2, Decimal("40.00")),
        Line("ADH-102", "Packing tape, brown, 50 mm", 5, Decimal("3.40")),
        Line("FLD-103", "Ring binder, A5, red", 12, Decimal("2.75")),
    ),
    tax_percent=20,
)
ADDRESS = f"{BUYER.street}, {BUYER.town}"
OWN = OwnCompany((BUYER.name,), (ADDRESS,))
SMALL = Style(Font.SANS, 9)
LAYOUTS = tuple(DEVELOPMENT_LAYOUTS)
CASES_AT_ONCE = 4
FOUND_TEXTS = (
    "CANCELLED - replaced by BP-122",
    "VOID",
    "Draft",
    "Already paid",
    "Thank you for your order",
    "Phone 01632 960 001",
    "Amount due: 20.00 EUR only",
    "Amount due: zero euros",
    "Amount due 20.00 (incl. VAT)",
    "20.00*",
    "Discount........12.00",
    "Amount due",
    "75.00",
    "0.00",
    "Order number: 2026/41",
    "2026/41",
    "BP-122",
    "ABC-123",
    "Invoice issued on 6th May 2026",
    "2026-05-06",
    "Commercial invoice AB-200",
    "ZZ00123456789012345678;billing@birch.example",
    "7 @ 3.40",
    "Page 2 of 2",
    "Commercial invoice IN-2026-03-14-002",
    "Discount........12.345%",
    "Commercial invoice IN 200",
    "Discount.50",
)


RANDOM_TEXTS = (
    "-cD7Gp:PGeRnE",
    "IQt-pc)D9UKIW6NpuanEE",
    "jm3h;aRM4",
    "pl.0U",
    "Ie2Kj",
    "(Fo4",
    "YZj5EGTyE0Wpx",
    "UbwBhMIE3JRc Fgn.",
)
TEXTS = (*FOUND_TEXTS, *RANDOM_TEXTS)


class ChangedSheet(Sheet):
    def __init__(self, changes: Mapping[str, str]) -> None:
        super().__init__()
        self.changes = changes

    @override
    def text(self, text: str, at: Point, style: Style) -> Place:
        return super().text(self.changes.get(text, text), at, style)


class Case(NamedTuple):
    pdf: bytes
    shown: InvoiceAnswers


class Decision(NamedTuple):
    reasons: tuple[Reason, ...]
    unknown_texts: tuple[str, ...]


def draw(
    layout: str,
    invoice: Invoice = INVOICE,
    changes: Mapping[str, str] | None = None,
) -> Case:
    sheet = ChangedSheet(changes or {})
    shown = DEVELOPMENT_LAYOUTS[layout](sheet, invoice)
    return Case(sheet.finish(), shown)


def places(shown: InvoiceAnswers) -> dict[str, Point]:
    first, second, last = shown.lines
    of_first = first.description.place
    price, amount = second.unit_price.place, last.amount.place
    total = shown.total.place
    return {
        "above everything": Point(230, 822),
        "below everything": Point(60, 18),
        "beside the total": Point(total.left - 70, total.bottom + 3),
        "under the total": Point(total.left, total.bottom - 11),
        "in the description": Point(of_first.right + 3, of_first.bottom + 2),
        "beside the description": Point(of_first.right + 14, of_first.bottom + 2),
        "right above an item": Point(price.left, price.top + 1),
        "right below an item": Point(price.left, price.bottom - 7),
        "beside a price": Point(price.right + 14, price.bottom + 2),
        "before a quantity": Point(
            second.quantity.place.left - 26,
            second.quantity.place.bottom + 2,
        ),
        "under an amount": Point(amount.left, amount.bottom - 11),
        "on another page": Point(100, 400),
    }


def add(layout: str, place: str, text: str) -> Case:
    sheet = Sheet()
    shown = DEVELOPMENT_LAYOUTS[layout](sheet, INVOICE)
    if place == "on another page":
        sheet.next_page()
    sheet.text(text, places(shown)[place], SMALL)
    return Case(sheet.finish(), shown)


def decide(
    case: Case,
    own: OwnCompany = OWN,
    supplier: Supplier = SUPPLIER,
) -> Decision:
    order = PurchaseOrder(
        case.shown.order_number.value,
        SUPPLIER.number,
        INVOICE.date,
        INVOICE.currency,
        INVOICE.lines,
    )
    register = Register.of((supplier,), (order,))
    with gateway_stand_in(lambda asked: right_answer(case.shown, asked)) as gateway:
        settings = GatewaySettings(url=gateway.url, key=SecretStr(KEY))
        reading = LocalReader(Gateway(settings)).read(
            case.pdf,
            Companies(own.names, (supplier.name,)),
        )
    check = check_document(case.pdf)
    texts = find_other_texts(case.pdf, reading, check.bank_accounts, own)
    unknown = find_unknown_texts(
        NOTHING_READ.model_copy(update={"other_texts": texts}),
        register.suppliers[supplier.name],
    )
    return Decision(register.decide(reading, check, texts), unknown)


def decide_all(cases: Iterable[Case]) -> list[Decision]:
    enough_on_a_slow_machine = patch.object(pdf_text, "MAX_SECONDS", 60)
    with enough_on_a_slow_machine, ThreadPoolExecutor(CASES_AT_ONCE) as pool:
        return list(pool.map(decide, cases))


def test_an_invoice_whose_every_text_is_known_goes_through() -> None:
    many_lines = replace(INVOICE, lines=INVOICE.lines[:1] * 40)
    plain = decide_all(draw(layout) for layout in LAYOUTS)
    on_two_pages = decide_all(draw(layout, many_lines) for layout in LAYOUTS)

    assert plain == [Decision((), ())] * len(LAYOUTS)
    assert [each.unknown_texts for each in on_two_pages] == [()] * len(LAYOUTS)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_one_added_text_stops_the_invoice_wherever_it_stands(layout: str) -> None:
    names = tuple(places(draw(layout).shown))
    shift = LAYOUTS.index(layout)
    cases = list(zip(cycle(names[shift:] + names[:shift]), TEXTS, strict=False))
    allowed = {"in the description": {Reason.UNKNOWN_TEXT, Reason.LINE_NOT_ON_ORDER}}

    decisions = decide_all(add(layout, place, text) for place, text in cases)

    let_through = [
        (place, text, decision)
        for (place, text), decision in zip(cases, decisions, strict=True)
        if allowed.get(place, {Reason.UNKNOWN_TEXT}).isdisjoint(decision.reasons)
    ]
    assert let_through == []


@pytest.mark.parametrize(
    ("own", "supplier", "unknown"),
    [
        (OWN, replace(SUPPLIER, street=""), f"{SUPPLIER.street}, {SUPPLIER.town}"),
        (OWN, replace(SUPPLIER, email=""), SUPPLIER.email),
        (OwnCompany((BUYER.name,), ()), SUPPLIER, ADDRESS),
        (OwnCompany((BUYER.name,), (BUYER.town,)), SUPPLIER, ADDRESS),
    ],
    ids=["street", "e-mail", "own address", "part of own address"],
)
def test_an_address_that_is_not_saved_is_the_text_that_is_named(
    own: OwnCompany,
    supplier: Supplier,
    unknown: str,
) -> None:
    decision = decide(draw("typewriter"), own, supplier)

    assert decision == Decision((Reason.UNKNOWN_TEXT,), (unknown,))


NUMBERS = ("BP17-204", "17-B204", "B17/204", "PE26-3007")
NO_NUMBERS = (
    "BP-17 VOID",
    "VOID BP-17",
    "BP-17 100",
    "BP-17-CANCELLED",
    "BP-17/COPY",
    "BP-17VOID",
    "BP-17VOID2",
    "BP-17-COPY2",
    "BP-17/REV2",
    "BP-17-2COPY3",
    "BP-17-V-O-I-D",
    "BP-17A",
    "2026-AB-14",
)


def test_a_number_is_known_only_when_a_digit_follows_every_later_letter() -> None:
    texts = NUMBERS + NO_NUMBERS

    as_invoice_number, as_order_number = (
        decide_all(
            draw("typewriter", replace(INVOICE, **{name: text})) for text in texts
        )
        for name in ("number", "order_number")
    )

    expected = [Decision((), ())] * len(NUMBERS)
    assert as_invoice_number == expected + [
        Decision((Reason.UNKNOWN_TEXT,), ("OUR REF :", text)) for text in NO_NUMBERS
    ]
    assert as_order_number == expected + [
        Decision((Reason.UNKNOWN_TEXT,), ("YOUR P.O. :", text)) for text in NO_NUMBERS
    ]


@pytest.mark.parametrize(
    ("layout", "printed", "changed", "unknown"),
    [
        ("classic", "Tax 20%", "Tax 45%", ("Tax 45%", "26.00")),
        ("classic", "Page 1 of 1", "Page 1 of 2", ("Page 1 of 2",)),
        ("classic", "Quantity", "Units", ("Units",)),
        ("classic", "Item", "Sum", ("Sum", "LMP-101", "ADH-102", "FLD-103")),
        ("classic", "Payment due", "Payment due from", ("Payment due from",)),
        ("modern", "PRICE EACH", "UNIT COST", ("UNIT COST",)),
        ("modern", "2026-04-15", "see below", ("DUE", "see below")),
        ("typewriter", "GOODS DELIVERED", "GOODS RETURNED", ("GOODS RETURNED",)),
        ("typewriter", "-" * 80, "-" * 79 + "x", ("-" * 79 + "x",)),
        ("typewriter", "PO-45007", "PO-45007 B", ("YOUR P.O. :", "PO-45007 B")),
    ],
)
def test_a_wording_that_is_not_on_the_list_is_named(
    layout: str,
    printed: str,
    changed: str,
    unknown: tuple[str, ...],
) -> None:
    decision = decide(draw(layout, changes={printed: changed}))

    assert Reason.UNKNOWN_TEXT in decision.reasons
    assert set(unknown) <= set(decision.unknown_texts)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_an_item_code_is_known_only_in_its_own_form(layout: str) -> None:
    first, *others = INVOICE.lines
    codes = ("2026/41", "120.00", "BP-122", "lmp-101", "LMP-1011", "LMP 101")

    decisions = decide_all(
        draw(layout, replace(INVOICE, lines=(replace(first, item=code), *others)))
        for code in codes
    )

    unknown = [decision.unknown_texts for decision in decisions]
    assert all(code in texts for code, texts in zip(codes, unknown, strict=True))


def test_a_label_and_its_value_in_one_text_are_known_together() -> None:
    joined = {"Invoice number": "Invoice number: PE26-3007", "PE26-3007": ""}
    again = {"Bill to": "Our ref: PE26-3007"}
    another = {"Bill to": "Our ref: PE26-3008"}

    *known, unknown = decide_all(
        draw("classic", changes=changes) for changes in (joined, again, another)
    )

    assert known == [Decision((), ())] * 2
    assert "Our ref: PE26-3008" in unknown.unknown_texts

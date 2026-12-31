from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from invoice_approval.rules import (
    DocumentFault,
    InvoiceLine,
    InvoiceValues,
    KnownSupplier,
    LineUse,
    Order,
    OrderLine,
    Reason,
    SavedRecords,
    choose_supplier,
    is_picked_for_check,
    match,
    people_needed,
)

PAPER = InvoiceLine(
    description="Copy paper A4",
    quantity=Decimal(10),
    unit_price=Decimal("4.50"),
    amount=Decimal("45.00"),
)
HALF_OF_PAPER = PAPER.model_copy(
    update={"quantity": Decimal(5), "amount": Decimal("22.50")},
)
LAMP = InvoiceLine(
    description="Desk lamp, white",
    quantity=Decimal(2),
    unit_price=Decimal("40.00"),
    amount=Decimal("80.00"),
)
INVOICE = InvoiceValues(
    supplier="Birch Paper Ltd",
    invoice_number="BP-17",
    order_number="PO-1",
    date=date(2026, 3, 14),
    currency="GBP",
    lines=(PAPER, LAMP),
    tax=Decimal("25.00"),
    total=Decimal("150.00"),
    bank_accounts=("GB00 TEST 0001",),
    document_faults=(),
    other_texts=(),
)
PAPER_ORDERED = OrderLine(UUID(int=11), "Copy paper A4", Decimal("4.50"), Decimal(10))
LAMP_ORDERED = OrderLine(UUID(int=12), "Desk lamp, white", Decimal("40.00"), Decimal(5))
BIRCH = KnownSupplier(
    UUID(int=1),
    1,
    "Birch Paper Ltd",
    "GB00 TEST 0001",
    is_named=True,
    street="2 Kiln Lane",
    town="Sorrel",
    email="billing@birch.example",
)
OTHER = BIRCH._replace(id=UUID(int=2), bank_account="GB00 TEST 0002")
ORDER = Order(
    id=UUID(int=3),
    version=1,
    supplier_id=BIRCH.id,
    currency="GBP",
    responsible=None,
    lines=(PAPER_ORDERED, LAMP_ORDERED),
)
SAVED = SavedRecords(
    ORDER,
    BIRCH,
    several_have_the_name=False,
    same_number_exists=False,
    same_number_rejected=False,
    account_changed=False,
    unsure_values=(),
)

type Changes = dict[str, object]


def with_lines(*lines: InvoiceLine) -> Changes:
    before_tax = sum((line.amount or Decimal(0) for line in lines), Decimal(0))
    return {"lines": lines, "tax": Decimal(0), "total": before_tax}


def paper(**changes: object) -> InvoiceLine:
    return PAPER.model_copy(update=changes)


def line_with_price(price: str, amount: str) -> InvoiceLine:
    return paper(
        quantity=Decimal(1),
        unit_price=Decimal(price),
        amount=Decimal(amount),
    )


def with_order_lines(*lines: OrderLine) -> SavedRecords:
    return SAVED._replace(order=ORDER._replace(lines=lines))


def test_an_invoice_that_agrees_with_its_order_goes_through_and_uses_it() -> None:
    assert match(INVOICE, SAVED) == (
        (),
        (LineUse(PAPER_ORDERED.id, Decimal(10)), LineUse(LAMP_ORDERED.id, Decimal(2))),
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"lines": (paper(description="copy  PAPER a4"), LAMP)},
        {"bank_accounts": ("gb00test0001", "GB00 TEST 0001")},
        with_lines(line_with_price("4.505", "4.505")),
        with_lines(paper(amount=Decimal("45.005"))),
        {"tax": Decimal("33.75"), "total": Decimal("158.75")},
        {"tax": Decimal(0), "total": Decimal(125)},
        {
            "other_texts": (
                "BIRCH  Paper Ltd",
                "2 Kiln Lane",
                "Sorrel",
                "2 Kiln Lane, Sorrel",
                "billing@birch.example",
            ),
        },
    ],
    ids=[
        "other letters and spaces",
        "the same account twice",
        "price half a cent off",
        "amount half a cent off",
        "tax of 27 %",
        "no tax",
        "texts of the supplier",
    ],
)
def test_a_difference_within_the_limits_goes_through(changes: Changes) -> None:
    assert match(INVOICE.model_copy(update=changes), SAVED).reasons == ()


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"other_texts": ("VOID",)}, "unknown_text"),
        ({"other_texts": ("Birch-Paper Ltd",)}, "unknown_text"),
        ({"other_texts": None}, "texts_not_checked"),
        ({"supplier": None}, "supplier_missing"),
        ({"invoice_number": None}, "invoice_number_missing"),
        ({"order_number": None}, "order_number_missing"),
        ({"date": None}, "date_missing"),
        ({"currency": None}, "currency_missing"),
        ({"tax": None}, "tax_missing"),
        ({"total": None}, "total_missing"),
        ({"lines": (paper(description=None), LAMP)}, "line_value_missing"),
        ({"lines": (paper(quantity=None), LAMP)}, "line_value_missing"),
        ({"lines": (paper(unit_price=None), LAMP)}, "line_value_missing"),
        ({"lines": (paper(amount=None), LAMP)}, "line_value_missing"),
        ({"invoice_number": "--"}, "invoice_number_unclear"),
        ({"invoice_number": "\u0412P-17"}, "invoice_number_unclear"),
        ({"invoice_number": "BP-17e\u0301"}, "invoice_number_unclear"),
        ({"document_faults": None}, "document_not_checked"),
        ({"bank_accounts": None}, "bank_account_not_known"),
        ({"bank_accounts": ()}, "bank_account_not_known"),
        ({"bank_accounts": ("GB00 TEST 0002",)}, "bank_account_differs"),
        ({"bank_accounts": ("GB00 TE\u017fT 0001",)}, "bank_account_differs"),
        (
            {"bank_accounts": ("GB00 TEST 0001", "GB00 TEST 0002")},
            "bank_account_differs",
        ),
        ({"currency": "EUR"}, "currency_differs"),
        (with_lines(paper(description="Copy paper A5")), "line_not_on_order"),
        (with_lines(HALF_OF_PAPER, HALF_OF_PAPER), "line_uncertain"),
        (with_lines(line_with_price("4.506", "4.506")), "price_differs"),
        (with_lines(line_with_price("4.40", "4.40")), "price_differs"),
        (with_lines(line_with_price("4.505", "4.51")), "price_differs"),
        (
            with_lines(paper(quantity=Decimal("10.01"), amount=Decimal("45.045"))),
            "not_enough_left",
        ),
        (
            with_lines(paper(quantity=Decimal(0), amount=Decimal(0)), LAMP),
            "amount_not_positive",
        ),
        (
            {
                "lines": (paper(quantity=Decimal(-10), amount=Decimal(-45)),),
                "tax": Decimal(-9),
                "total": Decimal(-54),
            },
            "amount_not_positive",
        ),
        (with_lines(paper(unit_price=Decimal("4.51"))), "line_sum_wrong"),
        ({"total": Decimal("150.01")}, "total_wrong"),
        ({"tax": Decimal("1E-28"), "total": Decimal(125)}, "total_wrong"),
        ({"tax": Decimal("33.76"), "total": Decimal("158.76")}, "tax_too_high"),
    ],
)
def test_one_thing_wrong_gives_its_reason_and_uses_nothing(
    changes: Changes,
    reason: str,
) -> None:
    assert match(INVOICE.model_copy(update=changes), SAVED) == ((reason,), ())


@pytest.mark.parametrize(
    ("price", "tax", "reasons", "uses"),
    [
        ("500.00", "0", ("total_too_large",), True),
        ("500.00", "2500", ("total_too_large", "tax_too_high"), False),
        ("499.00", "0", ("price_differs",), False),
    ],
    ids=["accepted", "one of two accepted", "another accepted"],
)
def test_an_invoice_uses_its_order_only_when_every_reason_is_accepted(
    price: str,
    tax: str,
    reasons: tuple[str, ...],
    *,
    uses: bool,
) -> None:
    amount = 10 * Decimal(price)
    line = paper(unit_price=Decimal(price), amount=amount)
    invoice = INVOICE.model_copy(
        update={
            "lines": (line,),
            "tax": Decimal(tax),
            "total": amount + Decimal(tax),
        },
    )
    saved = with_order_lines(PAPER_ORDERED._replace(unit_price=Decimal(500)))

    outcome = match(invoice, saved, frozenset({Reason.TOTAL_TOO_LARGE}))

    assert outcome.reasons == reasons
    assert outcome.uses == ((PAPER_ORDERED.id, Decimal(10)),) * uses


@pytest.mark.parametrize(("total", "people"), [("9999.99", 1), ("10000.00", 2)])
def test_a_total_at_the_limit_needs_two_people(total: str, people: int) -> None:
    invoice = INVOICE.model_copy(update={"total": Decimal(total)})

    assert people_needed(invoice) == people


@pytest.mark.parametrize("fault", DocumentFault)
def test_every_fault_of_the_document_is_a_reason(fault: DocumentFault) -> None:
    found = INVOICE.model_copy(update={"document_faults": (fault,)})

    assert match(found, SAVED).reasons == (fault.value,)


@pytest.mark.parametrize(
    ("saved", "reason"),
    [
        (SAVED._replace(order=None), "purchase_order_unknown"),
        (SAVED._replace(same_number_exists=True), "possible_duplicate"),
        (SAVED._replace(same_number_rejected=True), "same_number_rejected"),
        (SAVED._replace(account_changed=True), "bank_account_changed"),
        (SAVED._replace(unsure_values=(Reason.DATE_UNSURE,)), "date_unsure"),
        (
            SAVED._replace(supplier=BIRCH._replace(is_named=False)),
            "supplier_unknown",
        ),
        (
            SAVED._replace(supplier=OTHER._replace(bank_account=BIRCH.bank_account)),
            "supplier_differs",
        ),
        (
            with_order_lines(
                PAPER_ORDERED,
                LAMP_ORDERED,
                LAMP_ORDERED._replace(id=UUID(int=13)),
            ),
            "line_uncertain",
        ),
    ],
)
def test_a_record_that_does_not_agree_gives_its_reason(
    saved: SavedRecords,
    reason: str,
) -> None:
    assert match(INVOICE, saved) == ((reason,), ())


@pytest.mark.parametrize(
    ("before_tax", "tax", "reasons"),
    [("10.00", "2.70", ()), ("10.02", "2.71", ("tax_too_high",))],
)
def test_the_tax_has_no_allowance_for_rounding(
    before_tax: str,
    tax: str,
    reasons: tuple[str, ...],
) -> None:
    price = Decimal(before_tax)
    line = paper(quantity=Decimal(1), unit_price=price, amount=price)
    invoice = INVOICE.model_copy(
        update={"lines": (line,), "tax": Decimal(tax), "total": price + Decimal(tax)},
    )
    saved = with_order_lines(PAPER_ORDERED._replace(unit_price=price))

    assert match(invoice, saved).reasons == reasons


def test_lines_for_the_same_order_line_are_compared_each_and_together() -> None:
    dearer = paper(
        quantity=Decimal(6),
        unit_price=Decimal(5),
        amount=Decimal(30),
    )
    lines = with_lines(dearer, HALF_OF_PAPER)

    outcome = match(INVOICE.model_copy(update=lines), SAVED)

    assert outcome == (("line_uncertain", "price_differs", "not_enough_left"), ())


@pytest.mark.parametrize(("total", "passes"), [("4999.99", True), ("5000.00", False)])
def test_a_total_at_the_limit_goes_to_a_person(total: str, *, passes: bool) -> None:
    amount = Decimal(total)
    line = paper(quantity=Decimal(1), unit_price=amount, amount=amount)
    saved = with_order_lines(PAPER_ORDERED._replace(unit_price=amount))

    reasons = match(INVOICE.model_copy(update=with_lines(line)), saved).reasons

    assert reasons == (() if passes else ("total_too_large",))


def test_an_invoice_without_any_value_gives_every_reason_at_once() -> None:
    nothing = InvoiceValues(
        supplier=None,
        invoice_number=None,
        order_number=None,
        date=None,
        currency=None,
        lines=(),
        tax=None,
        total=None,
        bank_accounts=None,
        document_faults=(DocumentFault.NOT_READABLE, DocumentFault.HIDDEN_TEXT),
    )

    outcome = match(nothing, SAVED._replace(order=None, supplier=None))

    assert outcome == (
        (
            "not_readable",
            "hidden_text",
            "texts_not_checked",
            "supplier_missing",
            "invoice_number_missing",
            "order_number_missing",
            "date_missing",
            "currency_missing",
            "lines_missing",
            "tax_missing",
            "total_missing",
            "bank_account_not_known",
        ),
        (),
    )


def test_faults_in_several_places_are_all_named_once() -> None:
    lines = (
        paper(quantity=Decimal(11), unit_price=Decimal(5)),
        paper(description="Stapler", quantity=Decimal(-1)),
        paper(description="Hole punch"),
    )
    wrong = INVOICE.model_copy(
        update={"lines": lines, "currency": "EUR", "total": Decimal(5000)},
    )

    outcome = match(wrong, SAVED._replace(same_number_exists=True))

    assert set(outcome.reasons) == {
        Reason.POSSIBLE_DUPLICATE,
        Reason.CURRENCY_DIFFERS,
        Reason.AMOUNT_NOT_POSITIVE,
        Reason.LINE_SUM_WRONG,
        Reason.TOTAL_TOO_LARGE,
        Reason.TOTAL_WRONG,
        Reason.PRICE_DIFFERS,
        Reason.NOT_ENOUGH_LEFT,
        Reason.LINE_NOT_ON_ORDER,
    }
    assert len(outcome.reasons) == len(set(outcome.reasons))


@pytest.mark.parametrize(
    ("order", "suppliers", "chosen"),
    [
        (ORDER, (BIRCH,), BIRCH),
        (ORDER, (BIRCH, OTHER), BIRCH),
        (ORDER, (BIRCH._replace(is_named=False), OTHER), OTHER),
        (
            ORDER,
            (BIRCH._replace(is_named=False),),
            BIRCH._replace(is_named=False),
        ),
        (None, (OTHER,), OTHER),
        (None, (BIRCH, OTHER), None),
        (None, (), None),
    ],
    ids=[
        "the order's",
        "two of that name",
        "another than the order's",
        "no name",
        "no order",
        "no order and two of that name",
        "nobody",
    ],
)
def test_the_supplier_is_the_named_one_and_otherwise_the_orders(
    order: Order | None,
    suppliers: tuple[KnownSupplier, ...],
    chosen: KnownSupplier | None,
) -> None:
    assert choose_supplier(order, suppliers) == chosen


def test_one_in_twenty_is_picked_and_always_the_same_ones() -> None:
    picked = [number for number in range(1000) if is_picked_for_check(UUID(int=number))]

    assert picked == list(range(0, 1000, 20))

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from invoice_approval.confidence import Confidence
from invoice_approval.reading.reader import (
    Found,
    InvoiceReading,
    LineItem,
    Missing,
    Place,
    Source,
    WhyMissing,
)
from invoice_approval.sources import (
    ByAPerson,
    LineSources,
    NotFound,
    OnThePage,
    SourcedValues,
    TurnedDown,
    after_correction,
    find_unsure,
    take_from,
)

VERA = "user vera"
BY_VERA = ByAPerson(corrected_by=VERA)
ALL_BY_VERA = LineSources(
    description=BY_VERA,
    quantity=BY_VERA,
    unit_price=BY_VERA,
    amount=BY_VERA,
)


def at(row: int) -> Place:
    return Place(page=1, left=50, bottom=row, right=90, top=row + 10)


def found[T](value: T, *rows: int) -> Found[T]:
    return Found(value, tuple(Source(str(value), at(row)) for row in rows))


def item(description: str, row: int) -> LineItem:
    return LineItem(
        description=found(description, row),
        quantity=found(Decimal(2), row),
        unit_price=found(Decimal("4.50"), row),
        amount=found(Decimal("9.00"), row),
    )


def reading(*lines: LineItem) -> InvoiceReading:
    return InvoiceReading(
        supplier=found("Birch Paper Ltd", 700),
        invoice_number=found("BP-17", 690),
        order_number=Missing(WhyMissing.CONTRADICTION),
        date=found(date(2026, 3, 14), 680),
        currency=found("GBP", 300),
        lines=lines,
        tax=found(Decimal("3.00"), 320, 310),
        total=found(Decimal("30.00"), 300),
    )


def read_three_lines() -> SourcedValues:
    return take_from(reading(item("Tape", 500), item("Lamp", 490), item("Rope", 480)))


def test_a_value_has_every_place_it_was_read_from() -> None:
    values, sources = read_three_lines()

    assert values.tax == Decimal("3.00")
    assert sources.tax == OnThePage(
        places=(at(320), at(310)),
        confidence=Confidence.MEDIUM,
    )
    assert sources.lines[1].amount == OnThePage(
        places=(at(490),),
        confidence=Confidence.MEDIUM,
    )
    assert values.order_number is None
    assert sources.order_number == NotFound(missing=WhyMissing.CONTRADICTION)


def test_a_value_that_cannot_be_saved_is_missing_and_the_rest_is_kept() -> None:
    values, sources = take_from(reading(item("x" * 201, 500), item("\ud83d", 490)))

    assert [line.description for line in values.lines] == [None, None]
    assert [line.description for line in sources.lines] == [
        NotFound(missing="not_usable"),
        NotFound(missing="not_usable"),
    ]
    assert values.lines[0].quantity == 2


def test_only_the_corrected_values_have_the_person_as_their_source() -> None:
    values, sources = read_three_lines()
    tape, lamp, rope = values.lines
    dearer = lamp.model_copy(update={"unit_price": Decimal(5), "amount": Decimal(10)})
    corrected = values.model_copy(
        update={
            "order_number": "PO-1",
            "total": Decimal(30),
            "lines": (tape, dearer, rope),
        },
    )

    after = after_correction(values, sources, corrected, VERA)

    assert after == sources.model_copy(
        update={
            "order_number": BY_VERA,
            "lines": (
                sources.lines[0],
                sources.lines[1].model_copy(
                    update={"unit_price": BY_VERA, "amount": BY_VERA},
                ),
                sources.lines[2],
            ),
        },
    )


def test_a_value_below_the_limit_is_unsure_until_a_person_gives_it() -> None:
    low, lamp = item("Tape", 500), item("Lamp", 490)
    values, sources = take_from(
        replace(
            reading(
                replace(low, amount=replace(low.amount, confidence=Confidence.LOW)),
                lamp,
            ),
            date=replace(found(date(2026, 3, 14), 680), confidence=Confidence.LOW),
            tax=replace(found(Decimal(3), 320), confidence=Confidence.HIGH),
        ),
    )
    tape, *others = values.lines
    corrected = values.model_copy(
        update={
            "date": date(2026, 3, 15),
            "lines": (tape.model_copy(update={"amount": Decimal(8)}), *others),
        },
    )
    after = after_correction(values, sources, corrected, VERA)

    assert find_unsure(values, sources) == ("date_unsure", "line_value_unsure")
    assert find_unsure(corrected, after) == ()


def test_a_value_without_a_level_or_a_source_is_unsure() -> None:
    values, sources = read_three_lines()
    before_levels = sources.model_copy(update={"total": OnThePage(places=(at(300),))})

    assert find_unsure(values, sources) == ()
    assert find_unsure(values, before_levels) == ("total_unsure",)
    assert find_unsure(values, None) == (
        "supplier_unsure",
        "invoice_number_unsure",
        "date_unsure",
        "currency_unsure",
        "tax_unsure",
        "total_unsure",
        "line_value_unsure",
    )


def test_a_line_keeps_its_places_when_another_is_removed_or_added() -> None:
    values, sources = read_three_lines()
    _, lamp, rope = values.lines
    changed = lamp.model_copy(update={"description": "Desk"})

    removed = values.model_copy(update={"lines": (lamp, rope)})
    replaced = values.model_copy(update={"lines": (rope, lamp, rope, changed)})

    assert after_correction(values, sources, removed, VERA).lines == (
        sources.lines[1],
        sources.lines[2],
    )
    assert after_correction(values, sources, replaced, VERA).lines == (
        ALL_BY_VERA,
        sources.lines[1],
        ALL_BY_VERA,
        ALL_BY_VERA,
    )


def test_a_changed_line_keeps_its_other_places_when_another_line_is_removed() -> None:
    values, sources = read_three_lines()
    tape, _, rope = values.lines
    fewer = {"quantity": Decimal(1), "amount": Decimal("4.50")}
    corrected = values.model_copy(
        update={"lines": (tape.model_copy(update=fewer), rope)},
    )

    assert after_correction(values, sources, corrected, VERA).lines == (
        sources.lines[0].model_copy(update={"quantity": BY_VERA, "amount": BY_VERA}),
        sources.lines[2],
    )


def test_the_person_is_the_source_when_one_of_two_equal_lines_is_removed() -> None:
    values, sources = take_from(
        reading(item("Tape", 500), item("Tape", 490), item("Rope", 480)),
    )
    corrected = values.model_copy(update={"lines": values.lines[1:]})

    assert after_correction(values, sources, corrected, VERA).lines == (
        ALL_BY_VERA,
        sources.lines[2],
    )


def turned_down(proposed: str | None) -> InvoiceReading:
    missing = Missing(WhyMissing.NO_SOURCE, proposed)
    return InvoiceReading(
        supplier=missing,
        invoice_number=missing,
        order_number=missing,
        date=missing,
        currency=missing,
        lines=(LineItem(missing, missing, missing, missing),),
        tax=missing,
        total=missing,
    )


def test_only_five_values_keep_what_the_model_proposed() -> None:
    kept = take_from(turned_down("12.50")).sources.model_dump(mode="json")
    missing = {"missing": "no_source"}
    with_proposal = missing | {"proposed": "12.50"}

    assert kept == {
        "supplier": with_proposal,
        "invoice_number": with_proposal,
        "order_number": with_proposal,
        "date": with_proposal,
        "currency": with_proposal,
        "lines": [
            {
                "description": missing,
                "quantity": missing,
                "unit_price": missing,
                "amount": missing,
            },
        ],
        "tax": missing,
        "total": missing,
    }


def test_a_proposal_changes_neither_the_values_nor_what_is_unsure() -> None:
    with_proposals = take_from(turned_down("12.50"))
    without = take_from(turned_down(None))

    assert with_proposals.values == without.values
    assert find_unsure(*with_proposals) == find_unsure(*without) == ()


@pytest.mark.parametrize(
    ("proposed", "shown"),
    [
        ("Fri 30 Jan 2026", "2026-01-30"),
        ("June 30, 2026", "2026-06-30"),
        ("Sat 30 Jan 2026", "Sat 30 Jan 2026"),
        ("03/04/2026", "03/04/2026"),
        ("next week", "next week"),
    ],
)
def test_a_proposed_date_is_a_date_only_when_it_can_be_read_in_one_way(
    proposed: str,
    shown: str,
) -> None:
    source = take_from(turned_down(proposed)).sources.date

    assert source == TurnedDown(missing=WhyMissing.NO_SOURCE, proposed=shown)


@pytest.mark.parametrize(
    "proposed", ["x" * 201, "BP\x0017", "BP\x9217", "BP\u202e17", "\ud83d"],
)
def test_a_proposal_that_no_value_could_have_is_left_out(proposed: str) -> None:
    source = take_from(turned_down(proposed)).sources.supplier

    assert source == NotFound(missing=WhyMissing.NO_SOURCE)


def test_a_proposal_stays_until_the_person_gives_the_value() -> None:
    values, sources = take_from(turned_down("BP-17"))
    corrected = values.model_copy(update={"invoice_number": "BP-17"})

    after = after_correction(values, sources, corrected, VERA)

    assert after == sources.model_copy(update={"invoice_number": BY_VERA})

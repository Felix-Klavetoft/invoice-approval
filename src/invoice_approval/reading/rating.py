from dataclasses import replace
from typing import Any

from invoice_approval.confidence import Confidence
from invoice_approval.reading.reader import Found
from invoice_approval.rules import ROUNDING
lazy from invoice_approval.reading.reader import InvoiceReading, LineItem, Value

ONE_LEVEL_LOWER = {
    Confidence.HIGH: Confidence.MEDIUM,
    Confidence.MEDIUM: Confidence.LOW,
    Confidence.LOW: Confidence.LOW,
}


def rate(reading: InvoiceReading) -> InvoiceReading:
    sums_are_proven = isinstance(reading.total, Found)
    return replace(
        reading,
        supplier=_with(Confidence.HIGH, reading.supplier),
        tax=_with(Confidence.HIGH, reading.tax),
        total=_with(Confidence.HIGH, reading.total),
        lines=tuple(
            _rate_line(line, sums_are_proven=sums_are_proven) for line in reading.lines
        ),
    )


def lower(value: Value[Any]) -> Value[Any]:
    if isinstance(value, Found):
        return replace(value, confidence=ONE_LEVEL_LOWER[value.confidence])
    return value


def _rate_line(line: LineItem, *, sums_are_proven: bool) -> LineItem:
    quantity, unit_price, amount = line.quantity, line.unit_price, line.amount
    if not (
        isinstance(quantity, Found)
        and isinstance(unit_price, Found)
        and isinstance(amount, Found)
    ):
        return line
    if abs(quantity.value * unit_price.value - amount.value) > ROUNDING:
        description, numbers = Confidence.LOW, Confidence.LOW
    elif sums_are_proven:
        description, numbers = Confidence.MEDIUM, Confidence.HIGH
    else:
        return line
    return replace(
        line,
        description=_with(description, line.description),
        quantity=_with(numbers, quantity),
        unit_price=_with(numbers, unit_price),
        amount=_with(numbers, amount),
    )


def _with(confidence: Confidence, value: Value[Any]) -> Value[Any]:
    return replace(value, confidence=confidence) if isinstance(value, Found) else value

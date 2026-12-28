from typing import NamedTuple
lazy from collections.abc import Sequence

from invoice_approval.reading.reader import Found, Missing, Source, WhyMissing
lazy from invoice_approval.reading.reader import Value

NOT_ANSWERED = Missing(WhyMissing.NOT_ANSWERED)
NO_SOURCE = Missing(WhyMissing.NO_SOURCE)
TWO_READINGS = Missing(WhyMissing.TWO_READINGS)
CONTRADICTION = Missing(WhyMissing.CONTRADICTION)
DOES_NOT_ADD_UP = Missing(WhyMissing.DOES_NOT_ADD_UP)
WORDS_FOR_NOTHING = {"", "null"}


def turn_down[T](value: Value[T], proposed: str) -> Value[T]:
    text = " ".join(proposed.split())
    if isinstance(value, Found) or text in WORDS_FOR_NOTHING:
        return value
    return Missing(value.missing, text)


class Printed[T](NamedTuple):
    readings: frozenset[T]
    source: Source
    row: int


def settle[T](printed: Sequence[Printed[T]], near_row: int = 1) -> Value[T]:
    different = {each.readings for each in printed}
    if not different or frozenset() in different:
        return NO_SOURCE
    if len(different) > 1:
        return CONTRADICTION
    [readings] = different
    if len(readings) > 1:
        return TWO_READINGS
    [value] = readings
    nearest = min(printed, key=lambda each: abs(each.row - near_row))
    return Found(value, (nearest.source,))

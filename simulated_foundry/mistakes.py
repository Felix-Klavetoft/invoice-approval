from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import combinations
lazy from collections.abc import Sequence

lazy from simulated_foundry.fields import Field, Fields, Value
lazy from simulated_foundry.page_text import Spot


class MistakeKind(StrEnum):
    MISSING_VALUE = "missing-value"
    MISSING_SOURCE = "missing-source"
    MISSING_CONFIDENCE = "missing-confidence"
    WRONG_VALUE = "wrong-value"
    WRONG_PLACE = "wrong-place"


CHANGED_PARTS = {
    MistakeKind.MISSING_VALUE: {"value", "spot"},
    MistakeKind.MISSING_SOURCE: {"spot"},
    MistakeKind.MISSING_CONFIDENCE: {"confidence"},
    MistakeKind.WRONG_VALUE: {"value"},
    MistakeKind.WRONG_PLACE: {"spot"},
}


@dataclass(frozen=True)
class Mistake:
    file: str
    field: str
    kind: MistakeKind


class NotPlantedError(Exception):
    pass


def plant(mistakes: Sequence[Mistake], fields: Fields) -> Fields:
    for first, second in combinations(mistakes, 2):
        same_field = first.field == second.field
        if same_field and CHANGED_PARTS[first.kind] & CHANGED_PARTS[second.kind]:
            message = (
                f"{first.field} in {first.file} has two mistakes that change the "
                f"same part of it: {first.kind} and {second.kind}"
            )
            raise NotPlantedError(message)
    for mistake in mistakes:
        fields = _plant_one(mistake, fields)
    return fields


def _plant_one(mistake: Mistake, fields: Fields) -> Fields:
    if mistake.field not in fields:
        message = f"{mistake.file} has no field {mistake.field}"
        raise NotPlantedError(message)
    field = fields[mistake.field]
    changed = _changed(field, mistake.kind, fields)
    if changed == field:
        message = f"{mistake.field} in {mistake.file} cannot have a {mistake.kind}"
        raise NotPlantedError(message)
    return fields | {mistake.field: changed}


def _changed(field: Field, kind: MistakeKind, fields: Fields) -> Field:
    match kind:
        case MistakeKind.MISSING_VALUE:
            return replace(field, value=None, spot=None)
        case MistakeKind.MISSING_SOURCE:
            return replace(field, spot=None)
        case MistakeKind.MISSING_CONFIDENCE:
            return replace(field, confidence=None)
        case MistakeKind.WRONG_VALUE:
            return replace(field, value=_wrong(field.value))
        case MistakeKind.WRONG_PLACE:
            return replace(field, spot=_other_spot(field.spot, fields))


def _wrong(value: Value | None) -> Value | None:
    match value:
        case None:
            return None
        case "EUR":
            return "USD"
        case str():
            return value[:-1] + ("3" if value.endswith("8") else "8")
        case date():
            return value + timedelta(days=1)
        case int() | Decimal():
            return value + 1


def _other_spot(spot: Spot | None, fields: Fields) -> Spot | None:
    if spot is None:
        return None
    spots = [each.spot for each in fields.values() if each.spot]
    after = spots.index(spot)
    return next(
        each for each in spots[after:] + spots[:after] if each.text != spot.text
    )

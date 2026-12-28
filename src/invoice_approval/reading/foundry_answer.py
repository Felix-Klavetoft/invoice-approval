from typing import Literal
lazy from collections.abc import Mapping
lazy from datetime import date
lazy from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AnsweredField(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str | None = Field(default=None, alias="valueString")
    number: Decimal | None = Field(default=None, alias="valueNumber")
    day: date | None = Field(default=None, alias="valueDate")
    parts: dict[str, AnsweredField] = Field(default={}, alias="valueObject")
    entries: tuple[AnsweredField, ...] = Field(default=(), alias="valueArray")
    source: str | None = None
    confidence: float | None = None


class AnsweredPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int = Field(alias="pageNumber")
    height: float


class AnsweredInvoice(BaseModel):
    model_config = ConfigDict(frozen=True)

    unit: Literal["inch"]
    pages: tuple[AnsweredPage, ...]
    fields: dict[str, AnsweredField] = {}


class Analysis(BaseModel):
    contents: tuple[AnsweredInvoice]


NOT_GIVEN = AnsweredField()


def find(
    fields: Mapping[str, AnsweredField],
    name: str,
    *names_below: str,
) -> AnsweredField:
    field = fields.get(name, NOT_GIVEN)
    return find(field.parts, *names_below) if names_below else field

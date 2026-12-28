from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
lazy from collections.abc import Mapping

lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
lazy from invoice_approval.sample_invoices.numbers import SeededNumbers
lazy from simulated_foundry.page_text import AnyShown, Json, Place, Spot

type Value = str | int | date | Decimal
type Fields = dict[str, Field]


class Kind(StrEnum):
    STRING = "string"
    NUMBER = "number"
    DATE = "date"


@dataclass(frozen=True)
class Field:
    kind: Kind
    value: Value | None = None
    spot: Spot | None = None
    confidence: float | None = None

    def as_json(self) -> Json:
        answer: Json = {"type": self.kind.value}
        if self.value is not None:
            answer[f"value{self.kind.capitalize()}"] = _json_value(self.value)
        if self.spot:
            answer["spans"] = [self.spot.span]
        if self.confidence is not None:
            answer["confidence"] = self.confidence
        if self.spot:
            answer["source"] = self.spot.source
        return answer


@dataclass(frozen=True)
class FieldMaker:
    spots: Mapping[Place, Spot]
    numbers: SeededNumbers
    currency: str

    def extracted(self, shown: AnyShown) -> Field:
        return Field(
            _kind(shown.value),
            shown.value,
            self.spots[shown.place],
            self.confidence(),
        )

    def confidence(self) -> float:
        return self.numbers.between(300, 990) / 1000

    def money(self, name: str, amount: Field) -> Fields:
        return {
            f"{name}.Amount": amount,
            f"{name}.CurrencyCode": worked_out(self.currency),
        }

    def line(self, name: str, line: LineAnswers) -> Fields:
        return {
            f"{name}.Description": self.extracted(line.description),
            f"{name}.ProductCode": self.extracted(line.item),
            f"{name}.Quantity": self.extracted(line.quantity),
            **self.money(f"{name}.TotalAmount", self.extracted(line.amount)),
            **self.money(f"{name}.UnitPrice", self.extracted(line.unit_price)),
        }


def worked_out(value: Value) -> Field:
    return Field(_kind(value), value)


def invoice_fields(
    invoice: InvoiceAnswers,
    spots: Mapping[Place, Spot],
    numbers: SeededNumbers,
) -> Fields:
    make = FieldMaker(spots, numbers, invoice.currency.value)
    fields: Fields = {
        "InvoiceDate": make.extracted(invoice.date),
        "InvoiceId": make.extracted(invoice.invoice_number),
    }
    for position, line in enumerate(invoice.lines):
        fields |= make.line(f"LineItems.{position}", line)
    return {
        **fields,
        "PONumber": make.extracted(invoice.order_number),
        **make.money("SubtotalAmount", worked_out(invoice.subtotal.value)),
        **make.money("TaxDetails.0.Amount", make.extracted(invoice.tax)),
        **make.money("TaxDetails.0.NetAmount", make.extracted(invoice.subtotal)),
        **make.money("TotalAmount", make.extracted(invoice.total)),
        **make.money("TotalTaxAmount", worked_out(invoice.tax.value)),
        "VendorName": make.extracted(invoice.supplier),
        "VendorTaxId": Field(Kind.STRING, confidence=make.confidence()),
    }


def nested(fields: Fields) -> Json:
    groups: dict[str, Fields] = {}
    for path, field in fields.items():
        name, _, rest = path.partition(".")
        groups.setdefault(name, {})[rest] = field
    return {name: _node(group) for name, group in groups.items()}


def _node(group: Fields) -> Json:
    if "" in group:
        return group[""].as_json()
    parts = nested(group)
    if "0" in parts:
        return {"type": "array", "valueArray": list(parts.values())}
    return {"type": "object", "valueObject": parts}


def _kind(value: Value) -> Kind:
    match value:
        case str():
            return Kind.STRING
        case date():
            return Kind.DATE
        case int() | Decimal():
            return Kind.NUMBER


def _json_value(value: Value) -> str | float:
    match value:
        case date():
            return value.isoformat()
        case Decimal():
            return float(value)
        case str() | int():
            return value

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
lazy from datetime import date

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Supplier:
    number: str
    name: str
    street: str
    town: str
    email: str
    bank_account: str


@dataclass(frozen=True)
class Line:
    item: str
    description: str
    quantity: int
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        return self.quantity * self.unit_price


@dataclass(frozen=True)
class PurchaseOrder:
    number: str
    supplier_number: str
    date: date
    currency: str
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Invoice:
    supplier: Supplier
    number: str
    order_number: str
    date: date
    due_date: date
    currency: str
    lines: tuple[Line, ...]
    tax_percent: int

    @property
    def subtotal(self) -> Decimal:
        return sum((line.amount for line in self.lines), Decimal(0))

    @property
    def tax(self) -> Decimal:
        exact = self.subtotal * self.tax_percent / 100
        return exact.quantize(CENT, ROUND_HALF_UP)

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax


@dataclass(frozen=True)
class Buyer:
    name: str
    street: str
    town: str


BUYER = Buyer("Halvermere Workshops Ltd", "7 Tidemill Lane", "ZZ-20455 Corrandale")

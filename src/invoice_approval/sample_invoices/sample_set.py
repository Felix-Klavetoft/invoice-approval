from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
lazy from collections.abc import Mapping

from invoice_approval.sample_invoices.answers import SampleAnswers, SpecialAnswers
from invoice_approval.sample_invoices.model import (
    Invoice,
    Line,
    PurchaseOrder,
    Supplier,
)
from invoice_approval.sample_invoices.numbers import SeededNumbers
from invoice_approval.sample_invoices.sheet import Sheet
lazy from invoice_approval.sample_invoices.layouts import Layout

CURRENCY = "EUR"
NEVER_ASSIGNED_COUNTRY = "ZZ"
NEVER_VALID_CHECK_DIGITS = "00"
SUPPLIERS_PER_LAYOUT = 4
FIRST_ORDER_DAY = date(2026, 1, 5)

INVENTED_NAMES = (
    "Brimvane",
    "Drovanth",
    "Felmarrow",
    "Juvendale",
    "Krellmoor",
    "Lindovar",
    "Nybrask",
    "Ostrynd",
    "Pellandry",
    "Quarnholt",
    "Rostwyck",
    "Skarnholm",
    "Thrennick",
    "Ulverane",
    "Vostrelle",
    "Wexmarsh",
    "Yrsholt",
    "Zandrell",
)
TRADES = ("Office Supplies", "Packaging", "Tools", "Trading", "Workwear")
STREETS = ("Copperfield Row", "Heron Quay", "Lantern Street", "Orchard Way")
TOWNS = ("Eastmarrow", "Fallowmere", "Norvale", "Quillmarsh", "Wintercombe")


@dataclass(frozen=True)
class Goods:
    code: str
    name: str
    typical_cents: int
    variants: tuple[str, ...]


GOODS = (
    Goods("ADH", "Packing tape", 340, ("clear, 50 mm", "brown, 50 mm", "printed")),
    Goods("BOX", "Cardboard box", 185, ("small", "medium", "large, double wall")),
    Goods("CBL", "Extension cable", 1490, ("3 m", "5 m", "10 m, outdoor")),
    Goods("CHR", "Office chair", 18900, ("fabric, grey", "mesh, black", "high back")),
    Goods("FLD", "Ring binder", 275, ("A4, blue", "A4, black", "A5, red")),
    Goods("GLV", "Work gloves", 820, ("size 8", "size 9", "size 10, insulated")),
    Goods("INK", "Toner cartridge", 7450, ("black", "cyan", "magenta, high yield")),
    Goods("LMP", "Desk lamp", 3995, ("white", "black", "with clamp")),
    Goods("PAP", "Copy paper", 560, ("A4, 80 g", "A4, 100 g", "A3, 80 g")),
    Goods("SCR", "Wood screws", 1125, ("4 x 40 mm", "5 x 60 mm", "6 x 80 mm, 200 pcs")),
    Goods("SHV", "Steel shelf", 6480, ("80 cm", "100 cm", "120 cm, heavy duty")),
    Goods("WIP", "Cleaning wipes", 415, ("pack of 50", "pack of 100", "for screens")),
)
CATALOGUE = tuple(
    (f"{goods.code}-{number}", f"{goods.name}, {variant}", goods.typical_cents)
    for goods in GOODS
    for number, variant in enumerate(goods.variants, start=101)
)


@dataclass(frozen=True)
class Sample:
    pdf: bytes
    answers: SampleAnswers | SpecialAnswers


@dataclass(frozen=True)
class SampleSet:
    suppliers: tuple[Supplier, ...]
    purchase_orders: tuple[PurchaseOrder, ...]
    samples: tuple[Sample, ...]


def make_sample_set(seed: int, count: int, layouts: Mapping[str, Layout]) -> SampleSet:
    numbers = SeededNumbers(seed)
    layout_names = tuple(layouts)
    suppliers = _make_suppliers(numbers, SUPPLIERS_PER_LAYOUT * len(layouts))
    orders: list[PurchaseOrder] = []
    samples: list[Sample] = []
    for position in range(count):
        turn = position % len(layouts)
        supplier = numbers.pick(suppliers[turn :: len(layouts)])
        order = _make_order(numbers, position, supplier)
        invoice = _make_invoice(numbers, position, supplier, order)
        layout = layout_names[turn]
        sheet = Sheet()
        shown = layouts[layout](sheet, invoice)
        answers = SampleAnswers(f"{position + 1:04}.pdf", layout, shown)
        orders.append(order)
        samples.append(Sample(sheet.finish(), answers))
    return SampleSet(suppliers, tuple(orders), tuple(samples))


def _make_suppliers(numbers: SeededNumbers, count: int) -> tuple[Supplier, ...]:
    return tuple(
        Supplier(
            number=f"S-{position}",
            name=f"{name} {numbers.pick(TRADES)} Ltd",
            street=f"{numbers.between(1, 99)} {numbers.pick(STREETS)}",
            town=(
                f"{NEVER_ASSIGNED_COUNTRY}-{numbers.between(10000, 99999)} "
                f"{numbers.pick(TOWNS)}"
            ),
            email=f"accounts@{name.lower()}.example",
            bank_account=(
                f"{NEVER_ASSIGNED_COUNTRY}{NEVER_VALID_CHECK_DIGITS}"
                f"{numbers.below(10**18):018}"
            ),
        )
        for position, name in enumerate(
            numbers.pick_different(INVENTED_NAMES, count),
            start=101,
        )
    )


def _make_order(
    numbers: SeededNumbers,
    position: int,
    supplier: Supplier,
) -> PurchaseOrder:
    is_long = numbers.below(6) == 0
    line_count = numbers.between(17, 30) if is_long else numbers.between(1, 9)
    return PurchaseOrder(
        number=f"PO-{45001 + position}",
        supplier_number=supplier.number,
        date=FIRST_ORDER_DAY + timedelta(days=numbers.below(300)),
        currency=CURRENCY,
        lines=tuple(
            Line(
                item=item,
                description=description,
                quantity=numbers.between(1, 60),
                unit_price=Decimal(
                    typical_cents * numbers.between(80, 120) // 100,
                ).scaleb(-2),
            )
            for item, description, typical_cents in numbers.pick_different(
                CATALOGUE,
                line_count,
            )
        ),
    )


def _make_invoice(
    numbers: SeededNumbers,
    position: int,
    supplier: Supplier,
    order: PurchaseOrder,
) -> Invoice:
    is_part_delivery = numbers.below(4) == 0
    invoice_date = order.date + timedelta(days=numbers.between(2, 40))
    return Invoice(
        supplier=supplier,
        number=f"{supplier.name[:2].upper()}{invoice_date:%y}-{3001 + position}",
        order_number=order.number,
        date=invoice_date,
        due_date=invoice_date + timedelta(days=30),
        currency=order.currency,
        lines=tuple(
            Line(
                item=line.item,
                description=line.description,
                quantity=numbers.between(1, line.quantity)
                if is_part_delivery
                else line.quantity,
                unit_price=line.unit_price,
            )
            for line in order.lines
        ),
        tax_percent=numbers.pick((5, 10, 20)),
    )

import sys
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple
lazy from collections.abc import Callable, Sequence

SEED = 20261227
PAGE_HEIGHT = 842
CENT = Decimal("0.01")
SUPPLIERS = [
    "Northwind Pipe & Valve",
    "Harbour Street Printing",
    "Alder Office Supplies",
    "Bright Lane Cleaning",
    "Stonebridge Tools",
    "Quill and Paper Co",
    "Meadow Catering",
    "Ferrous Metalworks",
    "Lantern Lighting",
    "Tidewater Freight",
]
GOODS = [
    ("Copper pipe 22 mm", "14.25"),
    ("Ball valve 3/4 inch", "38.90"),
    ("Printed folders A4", "2.15"),
    ("Desk lamp, black", "49.00"),
    ("Floor cleaning, March", "310.00"),
    ("Steel bracket 90 x 60", "6.75"),
    ("Paper 80 g, box of 5", "27.40"),
    ("Lunch for meeting", "18.50"),
    ("Pallet delivery", "125.00"),
    ("LED panel 600 x 600", "72.30"),
    ("Drill bit set", "33.60"),
    ("Envelope C5, 500 pcs", "21.95"),
]


class Item(NamedTuple):
    description: str
    quantity: str
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        return self.unit_price * int(self.quantity)


class Tax(NamedTuple):
    percent: int
    net: Decimal

    @property
    def amount(self) -> Decimal:
        return (self.net * self.percent / 100).quantize(CENT)


@dataclass(frozen=True)
class Invoice:
    name: str
    layout: Layout
    supplier: str
    number: str
    order: str
    customer: str
    issued: date
    items: list[Item]
    taxes: list[Tax]

    @property
    def currency(self) -> str:
        return self.layout.currency

    @property
    def net(self) -> Decimal:
        return sum((item.amount for item in self.items), Decimal())

    @property
    def tax(self) -> Decimal:
        return sum((tax.amount for tax in self.taxes), Decimal())

    @property
    def total(self) -> Decimal:
        return self.net + self.tax


class Text(NamedTuple):
    left: float
    top: float
    text: str
    field: str = ""
    size: float = 10


class Layout(NamedTuple):
    currency: str
    percents: Sequence[int]
    draw: Callable[[Invoice], list[Text]]


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def across(top: float, cells: Sequence[tuple[float, str, str]]) -> list[Text]:
    return [Text(left, top, text, field) for left, text, field in cells]


def draw_letter(invoice: Invoice) -> list[Text]:
    facts = [
        ("Bill to", "Invoice number", invoice.number, "invoice_number"),
        ("Greenfield Hotels", "Invoice date", f"{invoice.issued}", "invoice_date"),
        (
            "12 Orchard Road",
            "Due date",
            f"{invoice.issued + timedelta(days=30)}",
            "",
        ),
        ("4410 Westhaven", "Your order", invoice.order, "order_number"),
        ("", "Customer number", invoice.customer, ""),
        ("", "Currency", invoice.currency, "currency"),
    ]
    texts = [
        Text(50, 50, invoice.supplier, "supplier", 18),
        Text(430, 50, "INVOICE", size=18),
        Text(50, 76, "7 Quay Street, 2201 Eastport"),
    ]
    for number, (address, label, value, field) in enumerate(facts):
        top = 130 + 16 * number
        texts += across(top, [(50, address, ""), (330, label, ""), (450, value, field)])
    texts += across(
        260,
        [
            (50, "Description", ""),
            (300, "Quantity", ""),
            (380, "Unit price", ""),
            (470, "Amount", ""),
        ],
    )
    top = 280
    for item in invoice.items:
        texts += across(
            top,
            [
                (50, item.description, "item"),
                (300, item.quantity, ""),
                (380, money(item.unit_price), ""),
                (470, money(item.amount), ""),
            ],
        )
        top += 18
    [tax] = invoice.taxes
    for label, amount, field in [
        ("Subtotal", invoice.net, ""),
        (f"VAT {tax.percent}%", tax.amount, "tax"),
        ("Total to pay", invoice.total, "total"),
    ]:
        top += 18
        texts += across(top, [(380, label, ""), (470, money(amount), field)])
    return texts


def draw_american(invoice: Invoice) -> list[Text]:
    issued = f"{invoice.issued:%B} {invoice.issued.day}, {invoice.issued.year}"
    due = invoice.issued + timedelta(days=15)
    texts = [
        Text(50, 50, f"Invoice #{invoice.number}", "invoice_number", 16),
        Text(50, 80, f"Date: {issued}", "invoice_date"),
        Text(50, 96, f"Payment due: {due:%B} {due.day}, {due.year}"),
        Text(50, 112, f"P.O. number: {invoice.order}", "order_number"),
        Text(50, 128, f"Customer no.: {invoice.customer}"),
        *across(160, [(50, "From", ""), (300, "To", "")]),
        *across(
            176,
            [(50, invoice.supplier, "supplier"), (300, "Greenfield Hotels", "")],
        ),
        *across(192, [(50, "88 Mill Road", ""), (300, "12 Orchard Road", "")]),
        *across(
            230,
            [
                (50, "Qty", ""),
                (90, "Item", ""),
                (320, "Price", ""),
                (420, "Line total", ""),
            ],
        ),
    ]
    top = 250
    for item in invoice.items:
        texts += across(
            top,
            [
                (50, item.quantity, "item"),
                (90, item.description, ""),
                (320, f"${money(item.unit_price)}", ""),
                (420, f"${money(item.amount)}", ""),
            ],
        )
        top += 16
    [tax] = invoice.taxes
    for label, amount, field in [
        ("Subtotal", invoice.net, ""),
        (f"Sales tax ({tax.percent}%)", tax.amount, "tax"),
        ("Total", invoice.total, "total"),
    ]:
        top += 16
        texts += across(top, [(320, label, ""), (420, f"${money(amount)}", field)])
    return texts


def draw_boxes(invoice: Invoice) -> list[Text]:
    due = invoice.issued + timedelta(days=30)
    texts = [
        Text(50, 50, "Tax invoice", size=20),
        *across(
            90,
            [
                (50, "Invoice no.", ""),
                (170, "Issue date", ""),
                (290, "Payment due", ""),
                (410, "Order ref.", ""),
            ],
        ),
        *across(
            106,
            [
                (50, invoice.number, "invoice_number"),
                (170, f"{invoice.issued:%d %b %Y}", "invoice_date"),
                (290, f"{due:%d %b %Y}", ""),
                (410, invoice.order, "order_number"),
            ],
        ),
        Text(50, 140, "Greenfield Hotels, 12 Orchard Road, 4410 Westhaven"),
        *across(
            180,
            [
                (50, "Item", ""),
                (250, "Net", ""),
                (330, "Rate", ""),
                (410, "Units", ""),
            ],
        ),
    ]
    top = 200
    for item in invoice.items:
        texts += across(
            top,
            [
                (50, item.description, "item"),
                (250, money(item.amount), ""),
                (330, money(item.unit_price), ""),
                (410, item.quantity, ""),
            ],
        )
        top += 16
    top += 16
    for tax in invoice.taxes:
        label = f"VAT {tax.percent}% on {money(tax.net)}"
        texts += across(top, [(50, label, ""), (250, money(tax.amount), "tax")])
        top += 16
    texts += across(
        top,
        [(50, "Total GBP incl. VAT", ""), (250, f"£{money(invoice.total)}", "total")],
    )
    issuer = f"Issued by {invoice.supplier}, 3 Dock Lane"
    return [*texts, Text(50, 780, issuer, "supplier")]


LAYOUTS = [
    Layout("EUR", [25], draw_letter),
    Layout("USD", [8], draw_american),
    Layout("GBP", [20, 5], draw_boxes),
]


def make_invoice(number: int) -> Invoice:
    def pick(purpose: str, below: int) -> int:
        seed = f"{SEED} {number} {purpose}".encode()
        return int.from_bytes(sha256(seed).digest()) % below

    layout = LAYOUTS[(number - 1) % len(LAYOUTS)]
    first = pick("goods", len(GOODS))
    items = [
        Item(description, str(1 + pick(description, 40)), Decimal(price))
        for description, price in (
            GOODS[(first + 5 * step) % len(GOODS)]
            for step in range(2 + pick("items", 4))
        )
    ]
    parts = len(layout.percents)
    return Invoice(
        name=f"invoice-{number:02}",
        layout=layout,
        supplier=SUPPLIERS[number - 1],
        number=f"{1000 + pick('number', 9000)}-{number:02}",
        order=f"PO-{10000 + pick('order', 90000)}",
        customer=f"C-{10000 + pick('customer', 90000)}",
        issued=date(2026, 1, 1) + timedelta(days=pick("issued", 330)),
        items=items,
        taxes=[
            Tax(percent, sum((item.amount for item in items[part::parts]), Decimal()))
            for part, percent in enumerate(layout.percents)
        ],
    )


INVOICES = {f"invoice-{number:02}": make_invoice(number) for number in range(1, 11)}


def to_pdf(texts: Sequence[Text]) -> bytes:
    page = "\n".join(
        f"BT /F1 {each.size} Tf {each.left} {PAGE_HEIGHT - each.top - each.size} Td "
        f"({escape(each.text)}) Tj ET"
        for each in texts
        if each.text
    ).encode("cp1252")
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 {PAGE_HEIGHT}] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica %b >>"
        % b"/Encoding /WinAnsiEncoding",
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(page), page),
    ]
    file = b"%PDF-1.4\n"
    starts: list[int] = []
    for number, part in enumerate(parts, 1):
        starts.append(len(file))
        file += b"%d 0 obj\n%b\nendobj\n" % (number, part)
    table = b"".join(b"%010d 00000 n \n" % start for start in starts)
    return (
        file
        + b"xref\n0 %d\n0000000000 65535 f \n%b" % (len(parts) + 1, table)
        + b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(parts) + 1)
        + b"startxref\n%d\n%%%%EOF\n" % len(file)
    )


def escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for invoice in INVOICES.values():
        file = folder / f"{invoice.name}.pdf"
        file.write_bytes(to_pdf(invoice.layout.draw(invoice)))


if __name__ == "__main__":
    main()

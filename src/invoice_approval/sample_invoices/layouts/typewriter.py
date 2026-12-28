from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
from invoice_approval.sample_invoices.layouts.formats import (
    in_groups_of_four,
    money,
    split_over_pages,
)
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line
from invoice_approval.sample_invoices.sheet import Align, Font, Point, Sheet, Style

TEXT = Style(Font.MONO, 10)
TEXT_RIGHT = Style(Font.MONO, 10, Align.RIGHT)
BOLD = Style(Font.MONO_BOLD, 10)
TITLE = Style(Font.MONO_BOLD, 12, Align.CENTER)

LEFT, RIGHT, MIDDLE = 57.5, 537.5, 297.5
VALUES = LEFT + 114
DETAILS = LEFT + 30
SPACING = 14
DASHES = "-" * 80
ENTRY = 2 * SPACING
FIRST_ENTRIES_TOP, LATER_ENTRIES_TOP = 520, 770
ENTRIES_ON_FIRST_PAGE, ENTRIES_ON_LATER_PAGES = 13, 22


def draw(sheet: Sheet, invoice: Invoice) -> InvoiceAnswers:
    supplier = invoice.supplier
    sheet.text("*** INVOICE ***", Point(MIDDLE, 790), TITLE)

    def labelled(row: int, label: str) -> Point:
        value_at = _value_at(row)
        sheet.text(f"{label:<16}:", Point(LEFT, value_at.y), TEXT)
        return value_at

    date = sheet.show(
        invoice.date,
        f"{invoice.date:%d-%b-%Y}".upper(),
        labelled(0, "DATE OF INVOICE"),
        TEXT,
    )
    number = sheet.show(invoice.number, invoice.number, labelled(1, "OUR REF"), TEXT)
    order = sheet.show(
        invoice.order_number,
        invoice.order_number,
        labelled(2, "YOUR P.O."),
        TEXT,
    )
    sheet.text(
        f"{invoice.due_date:%d-%b-%Y}".upper(),
        labelled(3, "PAY BEFORE"),
        TEXT,
    )
    currency = sheet.show(
        invoice.currency,
        invoice.currency,
        labelled(4, "CURRENCY"),
        TEXT,
    )
    total = sheet.show(
        invoice.total,
        money(invoice.total),
        labelled(5, "AMOUNT TO PAY"),
        BOLD,
    )
    bank_account = sheet.show(
        supplier.bank_account,
        in_groups_of_four(supplier.bank_account),
        labelled(6, "INTO ACCOUNT"),
        TEXT,
    )
    sheet.text(BUYER.name, labelled(8, "TO"), TEXT)
    sheet.text(f"{BUYER.street}, {BUYER.town}", _value_at(9), TEXT)
    shown_supplier = sheet.show(
        supplier.name,
        supplier.name,
        labelled(11, "FROM"),
        TEXT,
    )
    sheet.text(f"{supplier.street}, {supplier.town}", _value_at(12), TEXT)
    sheet.text(supplier.email, _value_at(13), TEXT)

    lines: list[LineAnswers] = []
    pages = split_over_pages(
        invoice.lines,
        ENTRIES_ON_FIRST_PAGE,
        ENTRIES_ON_LATER_PAGES,
    )
    top = FIRST_ENTRIES_TOP
    for page_number, entries in enumerate(pages, start=1):
        if page_number > 1:
            sheet.next_page()
            top = LATER_ENTRIES_TOP
        sheet.text(f"SHEET {page_number}/{len(pages)}", Point(RIGHT, 40), TEXT_RIGHT)
        lines.extend(_draw_entries(sheet, entries, top))

    y = top - ENTRY * len(pages[-1])
    sheet.text(DASHES, Point(LEFT, y), TEXT)
    sheet.text("GOODS", Point(DETAILS, y - SPACING), TEXT)
    subtotal = sheet.show(
        invoice.subtotal,
        money(invoice.subtotal),
        Point(RIGHT, y - SPACING),
        TEXT_RIGHT,
    )
    tax_at = y - 2 * SPACING
    sheet.text(f"TAX AT {invoice.tax_percent}%", Point(DETAILS, tax_at), TEXT)
    tax = sheet.show(invoice.tax, money(invoice.tax), Point(RIGHT, tax_at), TEXT_RIGHT)
    return InvoiceAnswers(
        supplier=shown_supplier,
        invoice_number=number,
        order_number=order,
        date=date,
        currency=currency,
        lines=tuple(lines),
        subtotal=subtotal,
        tax=tax,
        total=total,
        bank_account=bank_account,
    )


def _value_at(row: int) -> Point:
    return Point(VALUES, 760 - SPACING * row)


def _draw_entries(
    sheet: Sheet,
    entries: tuple[Line, ...],
    top: float,
) -> list[LineAnswers]:
    sheet.text("GOODS DELIVERED", Point(LEFT, top + 2 * SPACING), TEXT)
    sheet.text(DASHES, Point(LEFT, top + SPACING), TEXT)
    drawn: list[LineAnswers] = []
    for position, line in enumerate(entries):
        y = top - ENTRY * position
        item = sheet.show(line.item, line.item, Point(LEFT, y), TEXT)
        description = sheet.show(
            line.description,
            line.description,
            Point(LEFT + 60, y),
            TEXT,
        )
        below = y - SPACING + 2
        quantity = sheet.show(
            line.quantity,
            str(line.quantity),
            Point(DETAILS, below),
            TEXT,
        )
        times = sheet.text("@", Point(quantity.place.right + 6, below), TEXT)
        unit_price = sheet.show(
            line.unit_price,
            money(line.unit_price),
            Point(times.right + 6, below),
            TEXT,
        )
        amount = sheet.show(
            line.amount,
            money(line.amount),
            Point(RIGHT, below),
            TEXT_RIGHT,
        )
        drawn.append(LineAnswers(item, description, quantity, unit_price, amount))
    return drawn

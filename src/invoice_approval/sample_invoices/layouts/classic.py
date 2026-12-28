from enum import StrEnum

from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
from invoice_approval.sample_invoices.layouts.formats import (
    in_groups_of_four,
    money,
    split_over_pages,
)
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line
from invoice_approval.sample_invoices.sheet import Align, Font, Point, Sheet, Style

TEXT = Style(Font.SERIF, 10.5)
TEXT_RIGHT = Style(Font.SERIF, 10.5, Align.RIGHT)
BOLD = Style(Font.SERIF_BOLD, 10.5)
BOLD_RIGHT = Style(Font.SERIF_BOLD, 10.5, Align.RIGHT)
LETTERHEAD = Style(Font.SERIF_BOLD, 19)
TITLE = Style(Font.SERIF, 24, Align.RIGHT)
FOOTER = Style(Font.SERIF_ITALIC, 9, Align.CENTER)

LEFT, RIGHT, MIDDLE = 50, 545, 297.5
LABELS, VALUES = 350, 445
COLUMN_EDGES = (LEFT, 118, 330, 385, 465, RIGHT)
PADDING = 6
ROW = 20
FIRST_TABLE_TOP, LATER_TABLE_TOP = 585, 780
ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES = 16, 26


class Document(StrEnum):
    INVOICE = "Invoice"
    CREDIT_NOTE = "Credit note"


def draw(
    sheet: Sheet,
    invoice: Invoice,
    document: Document = Document.INVOICE,
) -> InvoiceAnswers:
    supplier = invoice.supplier
    shown_supplier = sheet.show(
        supplier.name,
        supplier.name,
        Point(LEFT, 778),
        LETTERHEAD,
    )
    sheet.text(f"{supplier.street}, {supplier.town}", Point(LEFT, 761), TEXT)
    sheet.text(supplier.email, Point(LEFT, 747), TEXT)
    sheet.line(Point(LEFT, 735), Point(RIGHT, 735))
    sheet.text(document.upper(), Point(RIGHT, 700), TITLE)

    sheet.text("Bill to", Point(LEFT, 675), BOLD)
    sheet.text(BUYER.name, Point(LEFT, 660), TEXT)
    sheet.text(BUYER.street, Point(LEFT, 646), TEXT)
    sheet.text(BUYER.town, Point(LEFT, 632), TEXT)

    sheet.text(f"{document} number", Point(LABELS, 675), BOLD)
    number = sheet.show(invoice.number, invoice.number, Point(VALUES, 675), TEXT)
    sheet.text(f"{document} date", Point(LABELS, 660), BOLD)
    date = sheet.show(
        invoice.date,
        f"{invoice.date.day} {invoice.date:%B %Y}",
        Point(VALUES, 660),
        TEXT,
    )
    sheet.text("Purchase order", Point(LABELS, 645), BOLD)
    order = sheet.show(
        invoice.order_number,
        invoice.order_number,
        Point(VALUES, 645),
        TEXT,
    )
    if document is Document.INVOICE:
        sheet.text("Payment due", Point(LABELS, 630), BOLD)
        due = f"{invoice.due_date.day} {invoice.due_date:%B %Y}"
        sheet.text(due, Point(VALUES, 630), TEXT)
    sheet.text("Currency", Point(LABELS, 615), BOLD)
    currency = sheet.show(
        invoice.currency,
        invoice.currency,
        Point(VALUES, 615),
        TEXT,
    )

    lines: list[LineAnswers] = []
    pages = split_over_pages(invoice.lines, ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES)
    table_top = FIRST_TABLE_TOP
    for page_number, rows in enumerate(pages, start=1):
        if page_number > 1:
            sheet.next_page()
            table_top = LATER_TABLE_TOP
        sheet.text(f"Page {page_number} of {len(pages)}", Point(MIDDLE, 40), FOOTER)
        lines.extend(_draw_table(sheet, rows, table_top))
    table_bottom = table_top - ROW * (len(pages[-1]) + 1)

    subtotal_at = table_bottom - 22
    sheet.text("Subtotal", Point(LABELS, subtotal_at), TEXT)
    subtotal = sheet.show(
        invoice.subtotal,
        money(invoice.subtotal),
        Point(RIGHT - PADDING, subtotal_at),
        TEXT_RIGHT,
    )
    tax_at = subtotal_at - 17
    sheet.text(f"Tax {invoice.tax_percent}%", Point(LABELS, tax_at), TEXT)
    tax = sheet.show(
        invoice.tax,
        money(invoice.tax),
        Point(RIGHT - PADDING, tax_at),
        TEXT_RIGHT,
    )
    sheet.line(Point(LABELS, tax_at - 7), Point(RIGHT, tax_at - 7))
    total_at = tax_at - 21
    sheet.text("Total", Point(LABELS, total_at), BOLD)
    total = sheet.show(
        invoice.total,
        money(invoice.total),
        Point(RIGHT - PADDING, total_at),
        BOLD_RIGHT,
    )

    payment_at = total_at - 45
    if supplier.bank_account:
        sheet.text("Please pay to bank account", Point(LEFT, payment_at), TEXT)
    bank_account = sheet.show(
        supplier.bank_account,
        in_groups_of_four(supplier.bank_account),
        Point(185, payment_at),
        BOLD,
    )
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


def _draw_table(sheet: Sheet, rows: tuple[Line, ...], top: float) -> list[LineAnswers]:
    item, description, quantity, unit_price, amount = (
        LEFT + PADDING,
        COLUMN_EDGES[1] + PADDING,
        COLUMN_EDGES[3] - PADDING,
        COLUMN_EDGES[4] - PADDING,
        RIGHT - PADDING,
    )
    header_at = top - ROW + PADDING
    sheet.text("Item", Point(item, header_at), BOLD)
    sheet.text("Description", Point(description, header_at), BOLD)
    sheet.text("Quantity", Point(quantity, header_at), BOLD_RIGHT)
    sheet.text("Unit price", Point(unit_price, header_at), BOLD_RIGHT)
    sheet.text("Amount", Point(amount, header_at), BOLD_RIGHT)

    drawn: list[LineAnswers] = []
    for position, line in enumerate(rows, start=2):
        y = top - ROW * position + PADDING
        drawn.append(
            LineAnswers(
                item=sheet.show(line.item, line.item, Point(item, y), TEXT),
                description=sheet.show(
                    line.description,
                    line.description,
                    Point(description, y),
                    TEXT,
                ),
                quantity=sheet.show(
                    line.quantity,
                    str(line.quantity),
                    Point(quantity, y),
                    TEXT_RIGHT,
                ),
                unit_price=sheet.show(
                    line.unit_price,
                    money(line.unit_price),
                    Point(unit_price, y),
                    TEXT_RIGHT,
                ),
                amount=sheet.show(
                    line.amount,
                    money(line.amount),
                    Point(amount, y),
                    TEXT_RIGHT,
                ),
            ),
        )

    bottom = top - ROW * (len(rows) + 1)
    for row in range(len(rows) + 2):
        y = top - ROW * row
        sheet.line(Point(LEFT, y), Point(RIGHT, y))
    for x in COLUMN_EDGES:
        sheet.line(Point(x, top), Point(x, bottom))
    return drawn

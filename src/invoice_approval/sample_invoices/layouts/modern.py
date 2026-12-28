from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
from invoice_approval.sample_invoices.layouts.formats import (
    in_groups_of_four,
    money,
    split_over_pages,
)
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line
from invoice_approval.sample_invoices.sheet import Align, Font, Point, Sheet, Style

CURRENCY_SIGNS = {"EUR": "€"}

TEAL, PALE, GREY, WHITE = "#0F5C63", "#E8F1F1", "#5F6B6D", "#FFFFFF"
TEXT = Style(Font.SANS, 9.5)
TEXT_RIGHT = Style(Font.SANS, 9.5, Align.RIGHT)
STRONG = Style(Font.SANS_BOLD, 11)
LABEL = Style(Font.SANS, 7.5, color=GREY)
LABEL_RIGHT = Style(Font.SANS, 7.5, Align.RIGHT, GREY)
BAND_TITLE = Style(Font.SANS_BOLD, 28, color=WHITE)
BAND_NAME = Style(Font.SANS_BOLD, 13, Align.RIGHT, WHITE)
BAND_TEXT = Style(Font.SANS, 8.5, Align.RIGHT, WHITE)
TOTAL_LABEL = Style(Font.SANS, 10, color=WHITE)
TOTAL = Style(Font.SANS_BOLD, 17, Align.RIGHT, WHITE)

LEFT, RIGHT, PAGE_WIDTH, PAGE_HEIGHT = 40, 555, 595.28, 841.89
BAND_BOTTOM = 735
FACTS_AT = (LEFT, 175, 305, 435)
DESCRIPTION, QUANTITY, UNIT_PRICE, AMOUNT = LEFT + 8, 315, 395, 475
ITEM = RIGHT - 8
ROW = 23
FIRST_TABLE_TOP, LATER_TABLE_TOP = 590, 790
ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES = 15, 23
TOTALS_LEFT = 330


def draw(sheet: Sheet, invoice: Invoice) -> InvoiceAnswers:
    supplier = invoice.supplier
    sheet.fill(Point(0, BAND_BOTTOM), Point(PAGE_WIDTH, PAGE_HEIGHT), TEAL)
    sheet.text("Invoice", Point(LEFT, 777), BAND_TITLE)
    shown_supplier = sheet.show(
        supplier.name,
        supplier.name,
        Point(RIGHT, 798),
        BAND_NAME,
    )
    sheet.text(supplier.street, Point(RIGHT, 782), BAND_TEXT)
    sheet.text(supplier.town, Point(RIGHT, 770), BAND_TEXT)
    sheet.text(supplier.email, Point(RIGHT, 758), BAND_TEXT)

    for x, label in zip(
        FACTS_AT,
        ("INVOICE NO.", "ISSUED", "DUE", "YOUR ORDER"),
        strict=True,
    ):
        sheet.text(label, Point(x, 710), LABEL)
    number_x, issued_x, due_x, order_x = FACTS_AT
    number = sheet.show(invoice.number, invoice.number, Point(number_x, 694), STRONG)
    date = sheet.show(
        invoice.date,
        invoice.date.isoformat(),
        Point(issued_x, 694),
        STRONG,
    )
    sheet.text(invoice.due_date.isoformat(), Point(due_x, 694), STRONG)
    order = sheet.show(
        invoice.order_number,
        invoice.order_number,
        Point(order_x, 694),
        STRONG,
    )
    sheet.text("BILLED TO", Point(LEFT, 660), LABEL)
    sheet.text(BUYER.name, Point(LEFT, 646), TEXT)
    sheet.text(f"{BUYER.street}, {BUYER.town}", Point(LEFT, 633), TEXT)

    lines: list[LineAnswers] = []
    pages = split_over_pages(invoice.lines, ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES)
    table_top = FIRST_TABLE_TOP
    for page_number, rows in enumerate(pages, start=1):
        if page_number > 1:
            sheet.next_page()
            table_top = LATER_TABLE_TOP
        sheet.text(f"{page_number} / {len(pages)}", Point(RIGHT, 30), LABEL_RIGHT)
        lines.extend(_draw_rows(sheet, rows, table_top))

    sheet.fill(Point(TOTALS_LEFT, 75), Point(RIGHT, 125), TEAL)
    sheet.text("Subtotal", Point(TOTALS_LEFT, 163), TEXT)
    subtotal = sheet.show(
        invoice.subtotal,
        money(invoice.subtotal),
        Point(ITEM, 163),
        TEXT_RIGHT,
    )
    sheet.text(f"Tax ({invoice.tax_percent}%)", Point(TOTALS_LEFT, 143), TEXT)
    tax = sheet.show(invoice.tax, money(invoice.tax), Point(ITEM, 143), TEXT_RIGHT)
    sheet.text("Total due", Point(TOTALS_LEFT + 10, 95), TOTAL_LABEL)
    total = sheet.show(invoice.total, money(invoice.total), Point(ITEM, 93), TOTAL)
    currency = sheet.show(
        invoice.currency,
        CURRENCY_SIGNS[invoice.currency],
        Point(total.place.left - 2, 93),
        TOTAL,
    )

    sheet.text("PAY TO ACCOUNT", Point(LEFT, 113), LABEL)
    bank_account = sheet.show(
        supplier.bank_account,
        in_groups_of_four(supplier.bank_account),
        Point(LEFT, 97),
        STRONG,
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


def _draw_rows(sheet: Sheet, rows: tuple[Line, ...], top: float) -> list[LineAnswers]:
    sheet.text("DESCRIPTION", Point(DESCRIPTION, top + 6), LABEL)
    sheet.text("QTY", Point(QUANTITY, top + 6), LABEL_RIGHT)
    sheet.text("PRICE EACH", Point(UNIT_PRICE, top + 6), LABEL_RIGHT)
    sheet.text("AMOUNT", Point(AMOUNT, top + 6), LABEL_RIGHT)
    sheet.text("ITEM CODE", Point(ITEM, top + 6), LABEL_RIGHT)

    drawn: list[LineAnswers] = []
    for position, line in enumerate(rows):
        row_top = top - ROW * position
        if position % 2 == 0:
            sheet.fill(Point(LEFT, row_top - ROW), Point(RIGHT, row_top), PALE)
        y = row_top - 15
        drawn.append(
            LineAnswers(
                description=sheet.show(
                    line.description,
                    line.description,
                    Point(DESCRIPTION, y),
                    TEXT,
                ),
                quantity=sheet.show(
                    line.quantity,
                    str(line.quantity),
                    Point(QUANTITY, y),
                    TEXT_RIGHT,
                ),
                unit_price=sheet.show(
                    line.unit_price,
                    money(line.unit_price),
                    Point(UNIT_PRICE, y),
                    TEXT_RIGHT,
                ),
                amount=sheet.show(
                    line.amount,
                    money(line.amount),
                    Point(AMOUNT, y),
                    TEXT_RIGHT,
                ),
                item=sheet.show(line.item, line.item, Point(ITEM, y), TEXT_RIGHT),
            ),
        )
    return drawn

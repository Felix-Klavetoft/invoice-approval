lazy from datetime import date

from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
from invoice_approval.sample_invoices.layouts.formats import (
    in_groups_of_four,
    money,
    split_over_pages,
)
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line
from invoice_approval.sample_invoices.sheet import Align, Font, Point, Sheet, Style

SAND, RUST, BROWN = "#F4EBDD", "#9A3B1B", "#6B5D4F"
TEXT = Style(Font.SANS, 9)
TEXT_RIGHT = Style(Font.SANS, 9, Align.RIGHT)
SMALL = Style(Font.SANS, 8, color=BROWN)
SMALL_RIGHT = Style(Font.SANS, 8, Align.RIGHT, BROWN)
TOTAL = Style(Font.SERIF_BOLD, 20, color=RUST)
SUPPLIER = Style(Font.SERIF_BOLD, 14, color=RUST)

PAGE_HEIGHT = 841.89
MARGIN_WIDTH, FACTS = 190, 24
QUANTITY, WHAT, CODE, EACH, SUM = 236, 246, 402, 496, 562
CONTENT = 212
ROW = 28
FIRST_ROWS_TOP, LATER_ROWS_TOP = 748, 788
ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES = 21, 24


def draw(sheet: Sheet, invoice: Invoice) -> InvoiceAnswers:
    supplier = invoice.supplier
    _start_page(sheet)
    sheet.text("What you bought", Point(CONTENT, 796), SUPPLIER)

    def fact(label: str, y: float) -> Point:
        sheet.text(label, Point(FACTS, y + 14), SMALL)
        return Point(FACTS, y)

    sheet.text("You pay", Point(FACTS, 784), SMALL)
    currency_at = Point(FACTS, 760)
    currency = sheet.show(invoice.currency, invoice.currency, currency_at, TEXT)
    total = sheet.show(
        invoice.total,
        money(invoice.total),
        Point(currency.place.right + 6, currency_at.y),
        TOTAL,
    )
    subtotal = sheet.show(
        invoice.subtotal,
        money(invoice.subtotal),
        fact("before tax", 722),
        TEXT,
    )
    tax = sheet.show(
        invoice.tax,
        money(invoice.tax),
        fact(f"{invoice.tax_percent}% tax", 688),
        TEXT,
    )
    sheet.text(_day(invoice.due_date), fact("no later than", 654), TEXT)
    bank_account = sheet.show(
        supplier.bank_account,
        in_groups_of_four(supplier.bank_account),
        fact("to our bank account", 620),
        TEXT,
    )
    number = sheet.show(
        invoice.number,
        invoice.number,
        fact("This is invoice", 560),
        TEXT,
    )
    date = sheet.show(invoice.date, _day(invoice.date), fact("sent on", 526), TEXT)
    order = sheet.show(
        invoice.order_number,
        invoice.order_number,
        fact("for your order", 492),
        TEXT,
    )
    sheet.text(BUYER.name, fact("Addressed to", 432), TEXT)
    sheet.text(BUYER.street, Point(FACTS, 419), TEXT)
    sheet.text(BUYER.town, Point(FACTS, 406), TEXT)

    shown_supplier = sheet.show(
        supplier.name,
        supplier.name,
        Point(CONTENT, 72),
        SUPPLIER,
    )
    sheet.text(f"{supplier.street}, {supplier.town}", Point(CONTENT, 56), SMALL)
    sheet.text(supplier.email, Point(CONTENT, 44), SMALL)

    lines: list[LineAnswers] = []
    pages = split_over_pages(invoice.lines, ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES)
    top = FIRST_ROWS_TOP
    for page_number, rows in enumerate(pages, start=1):
        if page_number > 1:
            sheet.next_page()
            _start_page(sheet)
            top = LATER_ROWS_TOP
        sheet.text(f"sheet {page_number} of {len(pages)}", Point(FACTS, 44), SMALL)
        lines.extend(_draw_rows(sheet, rows, top))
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


def _start_page(sheet: Sheet) -> None:
    sheet.fill(Point(0, 0), Point(MARGIN_WIDTH, PAGE_HEIGHT), SAND)


def _day(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b %Y}"


def _draw_rows(sheet: Sheet, rows: tuple[Line, ...], top: float) -> list[LineAnswers]:
    sheet.text("no.", Point(QUANTITY, top + 14), SMALL_RIGHT)
    sheet.text("what", Point(WHAT, top + 14), SMALL)
    sheet.text("code", Point(CODE, top + 14), SMALL)
    sheet.text("each", Point(EACH, top + 14), SMALL_RIGHT)
    sheet.text("sum", Point(SUM, top + 14), SMALL_RIGHT)

    drawn: list[LineAnswers] = []
    for position, line in enumerate(rows):
        y = top - ROW * (position + 1) + 12
        drawn.append(
            LineAnswers(
                quantity=sheet.show(
                    line.quantity,
                    str(line.quantity),
                    Point(QUANTITY, y),
                    TEXT_RIGHT,
                ),
                description=sheet.show(
                    line.description,
                    line.description,
                    Point(WHAT, y),
                    TEXT,
                ),
                item=sheet.show(line.item, line.item, Point(CODE, y), TEXT),
                unit_price=sheet.show(
                    line.unit_price,
                    money(line.unit_price),
                    Point(EACH, y),
                    TEXT_RIGHT,
                ),
                amount=sheet.show(
                    line.amount,
                    money(line.amount),
                    Point(SUM, y),
                    TEXT_RIGHT,
                ),
            ),
        )
        sheet.line(Point(CONTENT, y - 10), Point(SUM, y - 10), SAND)
    return drawn

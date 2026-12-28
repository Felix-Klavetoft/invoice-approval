from itertools import pairwise
lazy from datetime import date
lazy from decimal import Decimal

from invoice_approval.sample_invoices.answers import InvoiceAnswers, LineAnswers
from invoice_approval.sample_invoices.layouts.formats import (
    in_groups_of_four,
    split_over_pages,
)
from invoice_approval.sample_invoices.model import BUYER, Invoice, Line
from invoice_approval.sample_invoices.sheet import Align, Font, Point, Sheet, Style

LABEL = Style(Font.SANS_BOLD, 6.5)
LABEL_CENTER = Style(Font.SANS_BOLD, 6.5, Align.CENTER)
VALUE = Style(Font.SERIF, 11)
VALUE_CENTER = Style(Font.SERIF, 11, Align.CENTER)
TITLE = Style(Font.SANS_BOLD, 13, Align.CENTER)

LEFT, RIGHT, MIDDLE = 36, 560, 298
PARTIES_TOP, FACTS_TOP, FIRST_TABLE_TOP, LATER_TABLE_TOP = 790, 712, 670, 800
FACT_EDGES = (LEFT, 141, 266, 391, 486, RIGHT)
SUMS_TOP, SUMS_BOTTOM = 96, 58
SUM_EDGES = (LEFT, 126, 216, 326, RIGHT)
COLUMN_EDGES = (LEFT, 66, 146, 226, 276, 346, RIGHT)
ROW = 25
ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES = 20, 26


def draw(sheet: Sheet, invoice: Invoice) -> InvoiceAnswers:
    supplier = invoice.supplier
    sheet.text("SALES INVOICE", Point(MIDDLE, 803), TITLE)

    buyer_at, seller_at = _boxes(
        sheet,
        (LEFT, MIDDLE, RIGHT),
        (PARTIES_TOP, FACTS_TOP),
        ("CUSTOMER", "SELLER"),
    )
    for row, text in enumerate((BUYER.name, BUYER.street, BUYER.town)):
        sheet.text(text, Point(buyer_at.x, buyer_at.y - 14 * row), VALUE)
    shown_supplier = sheet.show(supplier.name, supplier.name, seller_at, VALUE)
    address = (supplier.street, supplier.town, supplier.email)
    for row, text in enumerate(address, start=1):
        sheet.text(text, Point(seller_at.x, seller_at.y - 14 * row), VALUE)

    order_at, number_at, date_at, due_at, currency_at = _boxes(
        sheet,
        FACT_EDGES,
        (FACTS_TOP, FIRST_TABLE_TOP),
        (
            "CUSTOMER ORDER",
            "DOCUMENT NO.",
            "DOCUMENT DATE",
            "PAYABLE BY",
            "AMOUNTS IN",
        ),
    )
    order = sheet.show(invoice.order_number, invoice.order_number, order_at, VALUE)
    number = sheet.show(invoice.number, invoice.number, number_at, VALUE)
    date = sheet.show(invoice.date, _day(invoice.date), date_at, VALUE)
    sheet.text(_day(invoice.due_date), due_at, VALUE)
    currency = sheet.show(invoice.currency, invoice.currency, currency_at, VALUE)

    lines: list[LineAnswers] = []
    pages = split_over_pages(invoice.lines, ROWS_ON_FIRST_PAGE, ROWS_ON_LATER_PAGES)
    top = FIRST_TABLE_TOP
    for page_number, rows in enumerate(pages, start=1):
        if page_number > 1:
            sheet.next_page()
            top = LATER_TABLE_TOP
        page = f"PAGE {page_number} / {len(pages)}"
        sheet.text(page, Point(MIDDLE, 36), LABEL_CENTER)
        lines.extend(_draw_table(sheet, rows, top, first_number=len(lines) + 1))

    net_at, tax_at, gross_at, account_at = _boxes(
        sheet,
        SUM_EDGES,
        (SUMS_TOP, SUMS_BOTTOM),
        ("NET", f"VAT {invoice.tax_percent}%", "GROSS", "REMIT TO"),
    )
    return InvoiceAnswers(
        supplier=shown_supplier,
        invoice_number=number,
        order_number=order,
        date=date,
        currency=currency,
        lines=tuple(lines),
        subtotal=sheet.show(
            invoice.subtotal,
            _plain(invoice.subtotal),
            net_at,
            VALUE,
        ),
        tax=sheet.show(invoice.tax, _plain(invoice.tax), tax_at, VALUE),
        total=sheet.show(invoice.total, _plain(invoice.total), gross_at, VALUE),
        bank_account=sheet.show(
            supplier.bank_account,
            in_groups_of_four(supplier.bank_account),
            account_at,
            VALUE,
        ),
    )


def _day(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def _plain(amount: Decimal) -> str:
    return f"{amount:.2f}"


def _boxes(
    sheet: Sheet,
    edges: tuple[float, ...],
    top_and_bottom: tuple[float, float],
    labels: tuple[str, ...],
) -> list[Point]:
    top, bottom = top_and_bottom
    for y in top_and_bottom:
        sheet.line(Point(edges[0], y), Point(edges[-1], y))
    for x in edges:
        sheet.line(Point(x, top), Point(x, bottom))
    values_at: list[Point] = []
    for left, label in zip(edges[:-1], labels, strict=True):
        sheet.text(label, Point(left + 4, top - 9), LABEL)
        values_at.append(Point(left + 4, top - 24))
    return values_at


def _draw_table(
    sheet: Sheet,
    rows: tuple[Line, ...],
    top: float,
    first_number: int,
) -> list[LineAnswers]:
    bottom = top - ROW * (len(rows) + 1)
    middles = [(left + right) / 2 for left, right in pairwise(COLUMN_EDGES)]
    labels = ("LINE", "NET", "UNIT PRICE", "UNITS", "ITEM", "GOODS")
    for middle, label in zip(middles, labels, strict=True):
        sheet.text(label, Point(middle, top - 15), LABEL_CENTER)
    for x in COLUMN_EDGES:
        sheet.line(Point(x, top), Point(x, bottom))
    sheet.line(Point(LEFT, top), Point(RIGHT, top))
    sheet.line(Point(LEFT, bottom), Point(RIGHT, bottom))

    number_x, net_x, price_x, units_x, item_x, goods_x = middles
    drawn: list[LineAnswers] = []
    for position, line in enumerate(rows):
        row_top = top - ROW * (position + 1)
        sheet.line(Point(LEFT, row_top), Point(RIGHT, row_top))
        y = row_top - 16
        sheet.text(str(first_number + position), Point(number_x, y), VALUE_CENTER)
        drawn.append(
            LineAnswers(
                amount=sheet.show(
                    line.amount,
                    _plain(line.amount),
                    Point(net_x, y),
                    VALUE_CENTER,
                ),
                unit_price=sheet.show(
                    line.unit_price,
                    _plain(line.unit_price),
                    Point(price_x, y),
                    VALUE_CENTER,
                ),
                quantity=sheet.show(
                    line.quantity,
                    str(line.quantity),
                    Point(units_x, y),
                    VALUE_CENTER,
                ),
                item=sheet.show(line.item, line.item, Point(item_x, y), VALUE_CENTER),
                description=sheet.show(
                    line.description,
                    line.description,
                    Point(goods_x, y),
                    VALUE_CENTER,
                ),
            ),
        )
    return drawn

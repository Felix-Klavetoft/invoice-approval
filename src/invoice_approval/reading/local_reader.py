from invoice_approval.reading.header import (
    find_currency,
    find_date,
    find_text,
    read_printed,
)
from invoice_approval.reading.line_items import match_items
from invoice_approval.reading.long_invoice import (
    MOST_LINES,
    MOST_LINES_IN_AN_ANSWER,
    rows_without_items,
    split_items,
)
from invoice_approval.reading.model_answer import (
    HEADER_INSTRUCTIONS,
    INSTRUCTIONS,
    HeaderAnswer,
    ItemsAnswer,
    ModelAnswer,
    check_format,
    instruct_for_items,
)
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.rating import rate
from invoice_approval.reading.reader import (
    Found,
    InvoiceReading,
    NotReadError,
    WhyNotRead,
)
from invoice_approval.reading.sender import find_supplier
from invoice_approval.reading.sums import find_tax_and_total
from invoice_approval.reading.values import turn_down
lazy from invoice_approval.reading.gateway import Gateway
lazy from invoice_approval.reading.header import PrintedInvoice
lazy from invoice_approval.reading.line_items import Tables
lazy from invoice_approval.reading.long_invoice import RowsOfItems
lazy from invoice_approval.reading.model_answer import Copied, CopiedItem
lazy from invoice_approval.reading.page import Document
lazy from invoice_approval.reading.reader import Companies, Value


class LocalReader:
    def __init__(self, gateway: Gateway) -> None:
        self._gateway = gateway

    def read(self, pdf: bytes, companies: Companies) -> InvoiceReading:
        document = lay_out(read_letters(pdf))
        if not document.rows:
            raise NotReadError(WhyNotRead.NO_TEXT)
        printed = read_printed(document, companies)
        return compare(self._ask(document, printed.tables), printed)

    def _ask(self, document: Document, tables: Tables) -> ModelAnswer:
        deadline = self._gateway.deadline()
        if len(tables.items) > MOST_LINES:
            raise NotReadError(WhyNotRead.TOO_MANY_LINES)
        if len(tables.items) <= MOST_LINES_IN_AN_ANSWER:
            every_row = range(1, len(document.rows) + 1)
            text = document.number_rows(every_row, tables.name_rows)
            content = self._gateway.ask(INSTRUCTIONS, text, deadline)
            return check_format(content, ModelAnswer)
        header = check_format(
            self._gateway.ask(
                HEADER_INSTRUCTIONS,
                document.number_rows(rows_without_items(document, tables)),
                deadline,
            ),
            HeaderAnswer,
        )
        items = tuple(
            item
            for rows in split_items(document, tables)
            for item in self._ask_for_items(document, tables, rows, deadline)
        )
        return ModelAnswer(items=items, **dict(header))

    def _ask_for_items(
        self,
        document: Document,
        tables: Tables,
        rows: RowsOfItems,
        deadline: float,
    ) -> tuple[CopiedItem, ...]:
        content = self._gateway.ask(
            instruct_for_items(rows.asked_for),
            document.number_rows(rows.shown, tables.name_rows),
            deadline,
        )
        return check_format(content, ItemsAnswer).items


def compare(answer: ModelAnswer, printed: PrintedInvoice) -> InvoiceReading:
    def keep_proposed[T](value: Value[T], *copied: Copied | None) -> Value[T]:
        return turn_down(value, " + ".join(each.text for each in copied if each))

    currency = find_currency(answer.currency, printed.currencies)
    tax, total = find_tax_and_total(answer.taxes, answer.total, printed.sums)
    if isinstance(currency, Found) and not isinstance(total, Found):
        currency = total
    reading = InvoiceReading(
        supplier=keep_proposed(
            find_supplier(answer.supplier, printed.sender),
            answer.supplier,
        ),
        invoice_number=keep_proposed(
            find_text(answer.invoice_number, printed.invoice_numbers),
            answer.invoice_number,
        ),
        order_number=keep_proposed(
            find_text(answer.order_number, printed.order_numbers),
            answer.order_number,
        ),
        date=keep_proposed(
            find_date(answer.invoice_date, printed.dates),
            answer.invoice_date,
        ),
        currency=keep_proposed(currency, answer.currency),
        lines=match_items(answer.items, printed.tables),
        tax=keep_proposed(tax, *answer.taxes),
        total=keep_proposed(total, answer.total),
    )
    return rate(reading)

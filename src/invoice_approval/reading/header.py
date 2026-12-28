from dataclasses import dataclass
lazy from collections.abc import Collection, Sequence
lazy from datetime import date

from invoice_approval.reading.currency import find_currencies, find_invoice_currencies
from invoice_approval.reading.facts import (
    find_invoice_dates,
    find_invoice_numbers,
    find_order_numbers,
)
from invoice_approval.reading.labelled import find_labelled
from invoice_approval.reading.line_items import find_tables
from invoice_approval.reading.printed import read_date
from invoice_approval.reading.reader import Found
from invoice_approval.reading.sender import find_sender
from invoice_approval.reading.sums import read_sums
from invoice_approval.reading.values import NO_SOURCE, NOT_ANSWERED, Printed, settle
lazy from invoice_approval.reading.line_items import Tables
lazy from invoice_approval.reading.model_answer import Copied
lazy from invoice_approval.reading.page import Document
lazy from invoice_approval.reading.reader import Companies, Value
lazy from invoice_approval.reading.sums import Sums


@dataclass(frozen=True)
class PrintedInvoice:
    sender: Value[str]
    invoice_numbers: list[Printed[str]]
    order_numbers: list[Printed[str]]
    dates: list[Printed[date]]
    currencies: list[Printed[str]]
    tables: Tables
    sums: Sums


def read_printed(document: Document, companies: Companies) -> PrintedInvoice:
    tables = find_tables(document)
    labelled = find_labelled(document, tables.rows)
    return PrintedInvoice(
        sender=find_sender(companies, document, tables.rows),
        invoice_numbers=find_invoice_numbers(document, tables.rows, labelled),
        order_numbers=find_order_numbers(document, tables.rows, labelled),
        dates=find_invoice_dates(document, tables.rows, labelled),
        currencies=find_invoice_currencies(document, tables.rows, labelled),
        tables=tables,
        sums=read_sums(document, tables, labelled),
    )


def find_text(copied: Copied | None, printed: Sequence[Printed[str]]) -> Value[str]:
    if copied is None:
        return NOT_ANSWERED
    return _agreed(settle(printed, copied.row), {" ".join(copied.text.split())})


def find_date(copied: Copied | None, printed: Sequence[Printed[date]]) -> Value[date]:
    if copied is None:
        return NOT_ANSWERED
    return _agreed(settle(printed, copied.row), read_date(copied.text))


def find_currency(copied: Copied | None, printed: Sequence[Printed[str]]) -> Value[str]:
    if copied is None:
        return NOT_ANSWERED
    answered = [each.code for each in find_currencies(copied.text)]
    value = settle(printed, copied.row)
    return _agreed(value, answered if len(set(answered)) == 1 else [])


def _agreed[T](printed: Value[T], answered: Collection[T | None]) -> Value[T]:
    if isinstance(printed, Found) and printed.value not in answered:
        return NO_SOURCE
    return printed

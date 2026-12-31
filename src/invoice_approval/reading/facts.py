import re
lazy from collections.abc import Collection, Sequence
lazy from datetime import date

from invoice_approval.reading.labels import Label
from invoice_approval.reading.printed import (
    HAS_CENTS,
    PAGE_NUMBER,
    find_dates,
    read_date,
)
from invoice_approval.reading.values import Printed
lazy from invoice_approval.reading.labelled import Labelled, ValueText
lazy from invoice_approval.reading.page import Document

CODE_PART = r"(?:[^\W\d_]{1,4}|[^\s\d]*\d\S*)"
CODE = re.compile(rf"(?=.*\d){CODE_PART}(?:\s{CODE_PART})*")
PLAIN_CODE_PART = r"(?:[A-Z]{1,4}|(?:[^\W\d]|[.#/-])*\d[\w.#/-]*)"
PLAIN_CODE = re.compile(rf"(?=.*\d){PLAIN_CODE_PART}(?:\s{PLAIN_CODE_PART})*")
CODE_AT_A_LABEL_WITH_COLON = re.compile(r"[^\d:]{2,}:\s*(?P<code>\S*\d\S*)")
ENDS_WITH_A_CODE = re.compile(r"(?:.*\s)?\S*\d\W*")
PURCHASE_ORDER = re.compile(r"P\.?O\b.*|PO\d.*", re.IGNORECASE)


def find_invoice_numbers(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> list[Printed[str]]:
    exact = _exact_codes_at(labelled, Label.INVOICE_NUMBER)
    maybe = codes_at(labelled, Label.MAYBE_INVOICE_NUMBER)
    if not exact and (
        not maybe or _has_a_code_without_a_label(document, table_rows, labelled)
    ):
        return []
    return [*exact, *maybe, *_codes_at_unknown_labels(document, table_rows, labelled)]


def find_order_numbers(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> list[Printed[str]]:
    exact = _exact_codes_at(labelled, Label.ORDER_NUMBER)
    maybe = codes_at(labelled, Label.MAYBE_ORDER_NUMBER)
    says_purchase_order = [
        PURCHASE_ORDER.fullmatch(text) for each in maybe for text in each.readings
    ]
    if not exact and (not maybe or not all(says_purchase_order)):
        return []
    return [*exact, *maybe, *_codes_at_unknown_labels(document, table_rows, labelled)]


def find_invoice_dates(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> list[Printed[date]]:
    exact = _dates_at(labelled, Label.INVOICE_DATE)
    if not exact and not _is_the_only_kind_of_date(document, table_rows, labelled):
        return []
    explained = {
        value.segment
        for each in labelled
        if each.label in {Label.INVOICE_DATE, Label.OTHER_DATE}
        for value in each.values
    }
    others = [
        Printed(read_date(text), segment.source(start, end), segment.row)
        for segment in document.segments
        if segment.row not in table_rows and segment not in explained
        for start, end in find_dates(segment.text)
        for text in [segment.text[start:end]]
    ]
    return [*exact, *others]


def _is_the_only_kind_of_date(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> bool:
    without_value = {each.segment for each in labelled if not each.values}
    first_table_row = min(table_rows, default=0)
    maybe = [
        each
        for each in labelled
        if each.label is Label.MAYBE_INVOICE_DATE and each.values
    ]
    has_a_date = any(find_dates(value.text) for each in maybe for value in each.values)
    return has_a_date and all(
        each.segment.row < first_table_row
        and all(value.segment.row == each.segment.row for value in each.values)
        and document.above(each.segment) not in without_value
        and document.left_of(each.segment) not in without_value
        for each in maybe
    )


def _values_at(labelled: Sequence[Labelled], label: Label) -> list[Printed[str]]:
    return [
        Printed(frozenset([value.text]), value.source, value.segment.row)
        for each in labelled
        if each.label is label
        for value in each.values
    ]


def codes_at(labelled: Sequence[Labelled], label: Label) -> list[Printed[str]]:
    return [
        printed
        for printed in _values_at(labelled, label)
        if all(_is_code(text) for text in printed.readings)
    ]


def _exact_codes_at(
    labelled: Sequence[Labelled],
    label: Label,
) -> list[Printed[str]]:
    return [
        printed._replace(
            readings=frozenset(
                text
                for text in printed.readings
                if _is_code(text) and PLAIN_CODE.fullmatch(text)
            ),
        )
        for printed in _values_at(labelled, label)
    ]


def _dates_at(labelled: Sequence[Labelled], label: Label) -> list[Printed[date]]:
    return [
        Printed(read_date(value.text), value.source, value.segment.row)
        for each in labelled
        if each.label is label
        for value in each.values
    ]


def _codes_at_unknown_labels(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> list[Printed[str]]:
    known = {each.segment for each in labelled}
    known |= {value.segment for value in _all_values(labelled)}
    return [
        *codes_at(labelled, Label.UNKNOWN_NUMBER),
        *(
            Printed(
                frozenset([found["code"]]),
                segment.source(found.start("code")),
                segment.row,
            )
            for segment in document.segments
            if segment.row not in table_rows and segment not in known
            for found in [CODE_AT_A_LABEL_WITH_COLON.fullmatch(segment.text)]
            if found and _is_code(found["code"])
        ),
    ]


def _has_a_code_without_a_label(
    document: Document,
    table_rows: Collection[int],
    labelled: Sequence[Labelled],
) -> bool:
    explained = {each.segment for each in labelled}
    explained |= {value.segment for value in _all_values(labelled)}
    return any(
        ENDS_WITH_A_CODE.fullmatch(segment.text)
        and segment not in explained
        and segment.row not in table_rows
        and not PAGE_NUMBER.fullmatch(segment.text)
        for segment in document.segments
    )


def _all_values(labelled: Sequence[Labelled]) -> list[ValueText]:
    return [value for each in labelled for value in each.values]


def _is_code(text: str) -> bool:
    return (
        CODE.fullmatch(text) is not None
        and not read_date(text)
        and not HAS_CENTS.search(text)
        and not PAGE_NUMBER.fullmatch(text)
    )

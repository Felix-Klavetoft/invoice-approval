import re
from decimal import Decimal
from itertools import combinations
from typing import NamedTuple
lazy from collections.abc import Collection, Iterator, Sequence

from invoice_approval.reading.labels import (
    AMOUNTS,
    LABELS_OF_NUMBERS_AND_NAMES,
    MONEY_NAMES,
    TOTALS,
    Label,
    classify,
)
from invoice_approval.reading.printed import (
    CURRENCY,
    HAS_CENTS,
    NUMBER,
    PAGE_NUMBER,
    PERCENT,
    find_dates,
    has_a_sign,
    read_money,
    read_number,
)
from invoice_approval.reading.reader import Found, Missing
from invoice_approval.reading.values import (
    DOES_NOT_ADD_UP,
    NO_SOURCE,
    NOT_ANSWERED,
    TWO_READINGS,
)
lazy from invoice_approval.reading.labelled import Labelled
lazy from invoice_approval.reading.line_items import Tables
lazy from invoice_approval.reading.model_answer import Copied
lazy from invoice_approval.reading.page import Document, Segment
lazy from invoice_approval.reading.reader import Place, Source, Value

MOST_PARTS = 10
LONGEST_LEADER = 1000
SIGNS = r"(?:[^\w\s$€£¥]|_)*"
NUMBERS = re.compile(r"(?<!\d)(?<!\d[.,])\d++(?:[.,]\d++)*+(?!\s*%)")
PERCENTAGES_WITHOUT_THE_LAST_DIGIT = re.compile(
    rf"(?:(?P<currency>(?:{CURRENCY}|¥)\s?)|(?<![\d.,]))\d[\d.,]*(?=\d\s*%)",
)
BEFORE_AN_AMOUNT = re.compile(
    rf"(?:{CURRENCY}|¥)(?:[:=]?\s?{SIGNS}|(?:\s?\.){{2,}}\s?)$",
)
AFTER_AN_AMOUNT = re.compile(
    rf"(?:{SIGNS}(?:\s{SIGNS})?|(?:\s?\.){{2,}}\s?)(?:{CURRENCY}|¥)",
)
BEFORE_CENTS_ALONE = re.compile(r"(?:^|\s)[.,]$")
CENTS = re.compile(r"\d\d")
SIGNS_AT_THE_END = re.compile(r"(?<=[^\W_])[\W_]+$")
OTHER_NAME = re.compile(r"[^\W\d_]{4}")


class Amount(NamedTuple):
    readings: frozenset[Decimal]
    source: Source
    row: int
    label: Label | None
    is_in_a_tax_label: bool = False

    @property
    def position(self) -> tuple[int, float]:
        return self.row, self.source.place.left


class ProvenSums(NamedTuple):
    tax: Decimal
    tax_rows: tuple[Amount, ...]
    total: Decimal
    totals: tuple[Amount, ...]


class UnprovenSums(NamedTuple):
    tax: Missing
    total: Missing


type Sums = ProvenSums | UnprovenSums


def read_sums(
    document: Document,
    tables: Tables,
    labelled: Sequence[Labelled],
) -> Sums:
    amounts = list(_find_amounts(document, tables, labelled))
    unproven = UnprovenSums(
        _why_unproven([each for each in amounts if each.label is Label.TAX]),
        _why_unproven([each for each in amounts if each.label in TOTALS]),
    )
    goods = _sum_of_the_items(tables)
    if (
        goods is None
        or any(len(each.readings) != 1 for each in amounts)
        or any(has_a_sign(segment.text) for segment in document.segments)
    ):
        return unproven
    totals = {_only(each) for each in amounts if each.label in TOTALS}
    first_item = min(item.row for item in tables.items)
    proofs = [
        proof
        for total in totals
        for proof in [_prove(amounts, goods, total, first_item)]
        if proof
    ]
    return proofs[0] if len(proofs) == 1 else unproven


def find_tax_and_total(
    taxes: Sequence[Copied],
    whole: Copied | None,
    sums: Sums,
) -> tuple[Value[Decimal], Value[Decimal]]:
    tax, total = _find_tax(taxes, sums), _find_total(whole, sums)
    if isinstance(tax, Found) and isinstance(total, Missing):
        return total, total
    if isinstance(total, Found) and isinstance(tax, Missing):
        return tax, tax
    return tax, total


def _find_total(copied: Copied | None, sums: Sums) -> Value[Decimal]:
    if copied is None:
        return NOT_ANSWERED
    if isinstance(sums, UnprovenSums):
        return sums.total
    if sums.total not in read_money(copied.text):
        return NO_SOURCE
    nearest = min(sums.totals, key=lambda each: abs(each.row - copied.row))
    return Found(sums.total, (nearest.source,))


def _find_tax(copied: Sequence[Copied], sums: Sums) -> Value[Decimal]:
    if not copied:
        return NOT_ANSWERED
    if isinstance(sums, UnprovenSums):
        return sums.tax
    named = [
        amount
        for amount in sums.tax_rows
        if any(_names(each, amount) for each in copied)
    ]
    names_only_taxes = all(
        any(_names(each, amount) for amount in sums.tax_rows) for each in copied
    )
    parts = [each for each in named if _only(each) or not sums.tax]
    groups = _split_into_groups(parts, frozenset([sums.tax]))
    if not names_only_taxes or not groups:
        return NO_SOURCE
    return Found(sums.tax, tuple(each.source for each in min(groups, key=len)))


def _names(copied: Copied, amount: Amount) -> bool:
    numbers = {
        reading
        for number in re.findall(NUMBER, copied.text)
        for reading in read_number(number)
    }
    return (
        copied.row == amount.row
        and _only(amount) in numbers
        and not has_a_sign(copied.text)
    )


def _why_unproven(amounts: Sequence[Amount]) -> Missing:
    if not amounts:
        return NO_SOURCE
    if any(len(each.readings) > 1 for each in amounts):
        return TWO_READINGS
    return DOES_NOT_ADD_UP


def _sum_of_the_items(tables: Tables) -> Decimal | None:
    goods = Decimal(0)
    for item in tables.items:
        cells = (item.quantity, item.unit_price, item.amount)
        if any(cell is None or len(cell.readings) != 1 for cell in cells):
            return None
        goods += sum(item.amount.readings if item.amount else ())
    return goods if tables.items else None


def _prove(
    amounts: Sequence[Amount],
    goods: Decimal,
    total: Decimal,
    first_item: int,
) -> ProvenSums | None:
    tax = total - goods
    totals = [each for each in amounts if each.label in TOTALS and _only(each) == total]
    first = min(each.row for each in totals)
    rest = [each for each in amounts if each not in totals]
    if tax < 0 or any(
        each.label is Label.TOTAL_TO_PAY
        or (each.label is Label.TOTAL and (_only(each) != goods or each.row > first))
        for each in rest
    ):
        return None
    taxes = [each for each in rest if each.label is Label.TAX]
    last_tax = max((each.position for each in taxes), default=(0, 0))
    end_of_the_sums = min(
        (each.position for each in totals if each.row > first_item),
        default=last_tax,
    )
    if any(each.position > end_of_the_sums for each in rest):
        return None
    tax_rows = _find_tax_rows(rest, goods, tax, total)
    return ProvenSums(tax, tax_rows, total, tuple(totals)) if tax_rows else None


def _find_tax_rows(
    amounts: Sequence[Amount],
    goods: Decimal,
    tax: Decimal,
    total: Decimal,
) -> tuple[Amount, ...]:
    sums = frozenset([goods, tax, total])
    whole = [each for each in amounts if _only(each) in sums]
    parts = [each for each in amounts if each not in whole]
    taxes = [each for each in parts if each.label is Label.TAX]
    nets = [each for each in parts if each.is_in_a_tax_label]
    if len(taxes) + len(nets) < len(parts):
        return ()
    groups_of_tax = _split_into_groups(list(filter(_only, taxes)), sums)
    groups_of_nets = _split_into_groups(list(filter(_only, nets)), frozenset([goods]))
    if groups_of_tax is None or groups_of_nets is None:
        return ()
    found = [
        amount
        for group in [*((each,) for each in whole), *groups_of_tax]
        if sum(map(_only, group)) == tax
        for amount in group
        if amount.label is Label.TAX
    ]
    without_tax = [
        each for each in amounts if each.label is Label.TAX and not _only(each)
    ]
    return (*found, *without_tax) if found else ()


def _split_into_groups(
    amounts: Sequence[Amount],
    sums: frozenset[Decimal],
) -> list[tuple[Amount, ...]] | None:
    if not amounts:
        return []
    if len(amounts) > MOST_PARTS:
        return None
    first, *others = amounts
    for size in range(len(others) + 1):
        for more in combinations(others, size):
            group = (first, *more)
            if sum(map(_only, group)) not in sums:
                continue
            left = [each for each in others if each not in more]
            groups = _split_into_groups(left, sums)
            if groups is not None:
                return [group, *groups]
    return None


def _only(amount: Amount) -> Decimal:
    [value] = amount.readings
    return value


def _find_amounts(
    document: Document,
    tables: Tables,
    labelled: Sequence[Labelled],
) -> Iterator[Amount]:
    labels = {
        value.segment: (each.label, value.start)
        for each in labelled
        for value in each.values
    }
    named_otherwise = {
        value.segment
        for each in labelled
        if each.label is Label.TAX
        for value in each.values
        if _has_another_name(document, each.segment, value.segment)
    }
    tax_labels = {each.segment for each in labelled if each.label is Label.TAX}
    columns = [
        segment.source(start).place
        for segment, (label, start) in labels.items()
        if label in {Label.TAX, *TOTALS} and read_money(segment.text[start:])
    ]
    table_starts: dict[int, int] = {}
    for row in sorted(tables.rows):
        table_starts.setdefault(document.rows[row - 1][0].page, row)
    for segment in document.segments:
        if segment.row in tables.rows:
            continue
        label, start = labels.get(segment, (None, 0))
        if label not in AMOUNTS:
            start = 0
        is_a_sum = label in {Label.TAX, *TOTALS}
        is_in_a_column = _is_in_one_of(columns, segment)
        end = len(segment.text)
        number = read_money(segment.text[start:])
        if number and (is_a_sum or is_in_a_column):
            source = segment.source(start)
            is_at_the_label = is_a_sum and segment not in named_otherwise
            yield Amount(
                number,
                source,
                segment.row,
                label if is_at_the_label else None,
            )
            end = start
        elif (
            is_in_a_column
            and segment.row > table_starts.get(segment.page, 0)
            and label not in LABELS_OF_NUMBERS_AND_NAMES
            and _has_an_unexplained_number(segment.text)
        ):
            yield Amount(frozenset(), segment.source(), segment.row, None)
        others = list(_amounts_in(segment, end))
        if is_a_sum and not number and not others and _is_unread(segment.text[start:]):
            others = [Amount(frozenset(), segment.source(start), segment.row, None)]
        for amount in others:
            yield amount._replace(is_in_a_tax_label=segment in tax_labels)


def _has_another_name(document: Document, label: Segment, amount: Segment) -> bool:
    row = document.rows[amount.row - 1]
    names = [
        segment
        for segment in row[: row.index(amount)]
        if segment == label or OTHER_NAME.search(segment.text)
    ]
    return amount != label and names != [] and names[-1] != label


def _amounts_in(segment: Segment, end: int) -> Iterator[Amount]:
    text = segment.text[:end]
    for found in PERCENTAGES_WITHOUT_THE_LAST_DIGIT.finditer(text):
        if found["currency"] or HAS_CENTS.search(found[0]):
            yield Amount(
                frozenset(),
                segment.source(*found.span()),
                segment.row,
                None,
            )
    dates = {
        found.span()
        for found in re.finditer(NUMBER, text)
        if find_dates(found[0]) == [(0, len(found[0]))]
    }
    for found in NUMBERS.finditer(text):
        number = found[0]
        before = text[max(0, found.start() - LONGEST_LEADER) : found.start()]
        is_money = (
            HAS_CENTS.search(number)
            or (CENTS.fullmatch(number) and BEFORE_CENTS_ALONE.search(before))
            or BEFORE_AN_AMOUNT.search(before)
            or AFTER_AN_AMOUNT.match(text, found.end())
            or classify(SIGNS_AT_THE_END.sub("", before)) in {Label.TAX, *TOTALS}
        )
        if is_money and found.span() not in dates:
            source = segment.source(*found.span())
            yield Amount(read_number(number), source, segment.row, None)


def _is_unread(text: str) -> bool:
    has_words = re.search(r"[^\W\d_]", MONEY_NAMES.sub(" ", text))
    return not has_words and _has_an_unexplained_number(text)


def _has_an_unexplained_number(text: str) -> bool:
    if PAGE_NUMBER.fullmatch(text):
        return False
    for start, end in reversed(find_dates(text)):
        text = text[:start] + text[end:]
    return re.search(r"\d", PERCENT.sub("", text)) is not None


def _is_in_one_of(columns: Collection[Place], segment: Segment) -> bool:
    place = segment.place
    return any(
        column.page == place.page
        and max(column.left, place.left) < min(column.right, place.right)
        for column in columns
    )

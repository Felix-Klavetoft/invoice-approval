import re
from datetime import date
from typing import NamedTuple, Self
lazy from collections.abc import Iterable

lazy from pydantic import JsonValue

from invoice_approval.approval_page.answers import CELLS, HEADER, Sources, Values
from invoice_approval.approval_page.forms import FormError
lazy from invoice_approval.approval_page.answers import Invoice, Source
lazy from invoice_approval.approval_page.core import Problem
lazy from invoice_approval.approval_page.forms import Form

EMPTY_LINES = 2
TEXT = (
    "Write at most 200 characters, on one line. Text that you paste can have hidden"
    " control characters, so type it instead."
)
EARLIEST_DATE = "2000-01-01"
AMOUNT = "Write digits with a point, such as 1250.50, and no other signs."
HOW_TO_WRITE = {
    "supplier": TEXT,
    "invoice_number": TEXT,
    "order_number": TEXT,
    "date": "Write the date as year, month and day, such as 2026-03-14."
    f" The earliest is {EARLIEST_DATE}.",
    "currency": "Write three capital letters, such as GBP.",
    "tax": AMOUNT,
    "total": AMOUNT,
    "description": TEXT,
    "quantity": AMOUNT,
    "unit_price": AMOUNT,
    "amount": AMOUNT,
}


class Proposal(NamedTuple):
    text: str
    can_be_used: bool


def proposals_of(invoice: Invoice) -> dict[str, Proposal]:
    sources = invoice.sources or Sources()
    proposals: dict[str, Proposal] = {}
    for name in HEADER:
        source: Source | None = getattr(sources, name)
        if source is not None and source.proposed is not None:
            can_be_used = _can_be_saved(name, source.proposed)
            proposals[name] = Proposal(source.proposed, can_be_used)
    return proposals


def _can_be_saved(name: str, text: str) -> bool:
    match name:
        case "date":
            return _is_a_day(text) and text >= EARLIEST_DATE
        case "currency":
            return re.fullmatch(r"[A-Z]{3}", text) is not None
        case _:
            return True


def _is_a_day(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


class DraftLine(NamedTuple):
    cells: dict[str, str]
    is_removed: bool

    @property
    def counts(self) -> bool:
        return not self.is_removed and any(self.cells.values())


class Draft(NamedTuple):
    invoice_version: int
    header: dict[str, str]
    lines: tuple[DraftLine, ...]

    @classmethod
    def of_invoice(cls, invoice: Invoice) -> Self:
        values = invoice.values or Values()
        lines = tuple(
            DraftLine(
                {name: getattr(line, name) or "" for name in CELLS},
                is_removed=False,
            )
            for line in values.lines
        )
        header = {name: getattr(values, name) or "" for name in HEADER}
        return cls(invoice.version, header, lines).with_empty_lines()

    @classmethod
    def of_form(cls, form: Form) -> Self:
        columns = {name: form.all(name) for name in CELLS}
        removed = set(form.all("remove"))
        rows = zip(*columns.values(), strict=False)
        return cls(
            form.whole_number("invoice_version"),
            {name: form.one(name).strip() for name in HEADER},
            tuple(
                DraftLine(
                    {
                        name: cell.strip()
                        for name, cell in zip(columns, row, strict=True)
                    },
                    is_removed=str(number) in removed,
                )
                for number, row in enumerate(rows, start=1)
            ),
        )

    def with_empty_lines(self) -> Self:
        empty = DraftLine(dict.fromkeys(CELLS, ""), is_removed=False)
        return self._replace(lines=(*self.lines, *[empty] * EMPTY_LINES))

    def with_proposal(self, name: str, proposals: dict[str, Proposal]) -> Self:
        if name not in proposals:
            raise FormError
        return self._replace(header=self.header | {name: proposals[name].text})

    def to_send(self) -> dict[str, JsonValue]:
        lines: list[JsonValue] = [
            {name: cell or None for name, cell in line.cells.items()}
            for line in self.lines
            if line.counts
        ]
        header = {name: text or None for name, text in self.header.items()}
        return {
            "invoice_version": self.invoice_version,
            "values": {**header, "lines": lines},
        }

    def faults(self, problems: Iterable[Problem]) -> dict[str, str]:
        sent = [number for number, line in enumerate(self.lines, 1) if line.counts]
        faults: dict[str, str] = {}
        for problem in problems:
            match problem.loc:
                case ("body", "values", "lines", int(at), str(name), *_):
                    faults[f"line-{sent[at]}-{name}"] = HOW_TO_WRITE[name]
                case ("body", "values", str(name), *_) if name in HOW_TO_WRITE:
                    faults[name] = HOW_TO_WRITE[name]
                case _:
                    pass
        return faults

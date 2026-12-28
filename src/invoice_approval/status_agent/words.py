import json
from datetime import UTC
from typing import NamedTuple
lazy from collections.abc import Callable, Mapping
lazy from datetime import date, datetime

from pydantic import BaseModel, TypeAdapter

MOST_LISTED = 20
MOST_EVENTS = 20
MOST_CHARACTERS = 100
WORDS = {
    "waiting_for_person": "waiting for a person",
    "approval_given": "approval given",
}


class Invoice(BaseModel):
    id: str
    supplier: str | None
    invoice_number: str | None
    date: date | None
    currency: str | None
    total: str | None


class FoundInvoice(Invoice):
    state: str


class Event(BaseModel):
    changed_at: datetime
    who: str
    what: str
    reasons: tuple[str, ...]


class InvoiceStatus(FoundInvoice):
    rejected_because: str | None
    history: tuple[Event, ...]


class Found[Item](BaseModel):
    count: int
    invoices: tuple[Item, ...]


class Shown(NamedTuple):
    heading: str
    found: int
    lines: list[str]
    order: str


WAITING = TypeAdapter(tuple[Invoice, ...])


def write(tool: str, arguments: Mapping[str, str], body: bytes) -> str:
    heading, found, lines, order = WRITERS[tool](arguments, body)
    if not found:
        return f"{heading}: none that you may see."
    limit = "" if found == len(lines) else f" The {len(lines)} {order} are shown."
    return "\n".join([f"{heading}: {found}.{limit}", *lines])


def write_found(arguments: Mapping[str, str], body: bytes) -> Shown:
    found = Found[FoundInvoice].model_validate_json(body)
    asked = [
        f"{words} {quoted(text) if name == 'supplier' else spelled_out(text)}"
        for name, words in (
            ("supplier", "from the supplier"),
            ("state", "in the state"),
            ("issued_from", "issued from"),
            ("issued_to", "issued up to"),
        )
        if (text := arguments.get(name))
    ]
    lines = [
        f"- {described(invoice)}. State: {spelled_out(invoice.state)}."
        for invoice in found.invoices
    ]
    return Shown(" ".join(["Invoices", *asked]), found.count, lines, "newest")


def write_status(arguments: Mapping[str, str], body: bytes) -> Shown:
    found = Found[InvoiceStatus].model_validate_json(body)
    heading = f"Invoices with the number {quoted(arguments['invoice_number'])}"
    lines = [with_history(invoice) for invoice in found.invoices]
    return Shown(heading, found.count, lines, "newest")


def write_waiting(_arguments: Mapping[str, str], body: bytes) -> Shown:
    waiting = WAITING.validate_json(body)
    lines = [f"- {described(invoice)}." for invoice in waiting[:MOST_LISTED]]
    return Shown("Invoices that wait for a person", len(waiting), lines, "oldest")


WRITERS: dict[str, Callable[[Mapping[str, str], bytes], Shown]] = {
    "find_invoices": write_found,
    "show_invoice": write_status,
    "list_waiting": write_waiting,
}


def with_history(invoice: InvoiceStatus) -> str:
    left_out = len(invoice.history) - MOST_EVENTS
    lines = [f"- {described(invoice)}. State: {spelled_out(invoice.state)}."]
    if left_out > 0:
        lines.append(f"  The first {left_out} events are left out.")
    lines += [f"  {told(event)}" for event in invoice.history[-MOST_EVENTS:]]
    if invoice.rejected_because is not None:
        lines.append(f"  Rejected because: {quoted(invoice.rejected_because)}")
    return "\n".join(lines)


def told(event: Event) -> str:
    time = f"{event.changed_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
    reasons = ", ".join(map(spelled_out, event.reasons))
    because = f". Reasons: {reasons}" if reasons else ""
    return f"{time}: {spelled_out(event.what)}, by {event.who}{because}"


def described(invoice: Invoice) -> str:
    number = (
        f"Without a number, id {invoice.id}"
        if invoice.invoice_number is None
        else quoted(invoice.invoice_number)
    )
    supplier = "no supplier" if invoice.supplier is None else quoted(invoice.supplier)
    issued = "no date" if invoice.date is None else f"issued {invoice.date}"
    total = (
        "no total"
        if invoice.total is None
        else f"total {invoice.total} {invoice.currency or 'in an unknown currency'}"
    )
    return f"{number}, {supplier}, {issued}, {total}"


def spelled_out(word: str) -> str:
    return WORDS.get(word, word.replace("_", " "))


def quoted(text: str) -> str:
    kept = f"{text[:MOST_CHARACTERS]}..." if len(text) > MOST_CHARACTERS else text
    printable = "".join(mark if mark.isprintable() else " " for mark in kept)
    return json.dumps(printable, ensure_ascii=False)

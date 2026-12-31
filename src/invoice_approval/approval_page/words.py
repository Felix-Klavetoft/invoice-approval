import re
from decimal import Decimal
from typing import NamedTuple
lazy from collections.abc import Iterable, Iterator
lazy from datetime import datetime

lazy from pydantic import JsonValue

from invoice_approval.approval_page.answers import CELLS, HEADER
from invoice_approval.local_issuer import USERS
lazy from invoice_approval.approval_page.answers import Change

REASONS = {
    "credit_note": "The document is a credit note.",
    "several_invoices": "The file seems to hold more than one invoice.",
    "hidden_text": "The file has text that the page does not show.",
    "not_readable": "The file could not be opened and checked.",
    "payment_made": "The page mentions a payment, a deposit or a balance.",
    "check_not_finished": "The check of the file did not finish.",
    "document_not_checked": "The page could not be compared with the text in the file.",
    "reader_cannot_read": "The reader could not read the file.",
    "reader_did_not_answer": "The reader did not answer.",
    "unknown_text": "The page has text that the program does not know.",
    "texts_not_checked": "The texts on the pages were not checked.",
    "supplier_missing": "The supplier is missing.",
    "invoice_number_missing": "The invoice number is missing.",
    "order_number_missing": "The order number is missing.",
    "date_missing": "The date is missing.",
    "currency_missing": "The currency is missing.",
    "lines_missing": "The lines are missing.",
    "line_value_missing": "A value is missing in a line.",
    "tax_missing": "The tax is missing.",
    "total_missing": "The total is missing.",
    "supplier_unsure": "The supplier may have been read wrong.",
    "invoice_number_unsure": "The invoice number may have been read wrong.",
    "order_number_unsure": "The order number may have been read wrong.",
    "date_unsure": "The date may have been read wrong.",
    "currency_unsure": "The currency may have been read wrong.",
    "line_value_unsure": "A value in a line may have been read wrong.",
    "tax_unsure": "The tax may have been read wrong.",
    "total_unsure": "The total may have been read wrong.",
    "invoice_number_unclear": "The invoice number has unusual letters, or none at all.",
    "supplier_unknown": "No single saved supplier has the name on the invoice.",
    "supplier_uncertain": "Several saved suppliers have the name on the invoice.",
    "purchase_order_unknown": "No saved order has this order number.",
    "supplier_differs": "The order is from another supplier.",
    "currency_differs": "The order is in another currency.",
    "possible_duplicate": "Another invoice from the supplier has the same number.",
    "same_number_rejected": "An invoice with the same number was rejected before.",
    "bank_account_not_known": "No bank account could be read from the invoice.",
    "bank_account_differs": "The bank account is not the supplier's saved one.",
    "bank_account_changed": "The supplier's saved bank account was changed, and no"
    " invoice from the supplier has been approved by a person since then.",
    "line_not_on_order": "A line is not on the order.",
    "line_uncertain": "It is not certain which order line a line belongs to.",
    "price_differs": "A price differs from the order.",
    "not_enough_left": "The order does not have enough left.",
    "amount_not_positive": "An amount is zero or negative.",
    "line_sum_wrong": "In a line, quantity times price is not the amount.",
    "total_wrong": "The lines and the tax do not add up to the total.",
    "tax_too_high": "The tax is high for the amount.",
    "total_too_large": "The total is too large to go through without a person.",
}
WHY_MISSING = {
    "not_answered": "The reader gave no value",
    "no_source": "Not found at its label on the page",
    "two_readings": "Can be read in two ways",
    "contradiction": "The page shows different values",
    "does_not_add_up": "The amounts do not add up",
    "not_usable": "Cannot be saved as it is written",
}
STATES = {
    "received": "Not read yet",
    "read": "Read",
    "waiting_for_person": "Waits for a person",
    "approved": "Approved",
    "rejected": "Rejected",
    "failed": "Failed",
}
PROGRAMS = {
    "delivery key": "the inbox",
    "processing": "the program that reads invoices",
}
NAMES = {f"user {user.user_id}": name for name, user in USERS.items()}
CODE = re.compile(r"[a-z]+(?:_[a-z]+)+")
MINUTES_IN_AN_HOUR = 60
HOURS_IN_A_DAY = 24


class Event(NamedTuple):
    when: datetime
    who: str
    what: tuple[str, ...]


def reason(code: str) -> str:
    return REASONS.get(code, f"{spelled_out(code).capitalize()}.")


def why_missing(code: str) -> str:
    return WHY_MISSING.get(code, spelled_out(code).capitalize())


def state(code: str) -> str:
    return STATES.get(code, spelled_out(code).capitalize())


def spelled_out(text: str) -> str:
    return CODE.sub(lambda found: found[0].replace("_", " "), text)


def person(who: object) -> str:
    text = str(who)
    return NAMES.get(text) or PROGRAMS.get(text) or text


def people(names: Iterable[str]) -> str:
    return " and ".join(map(person, names))


def amount(text: str) -> str:
    return f"{Decimal(text):,f}"


def account(text: str) -> str:
    compact = "".join(text.split())
    return " ".join(compact[at : at + 4] for at in range(0, len(compact), 4))


def moment(when: datetime) -> str:
    local = when.astimezone()
    return f"{local.day} {local:%B %Y, %H:%M}"


def how_long(since: datetime, now: datetime) -> str:
    minutes = int((now - since).total_seconds()) // 60
    if minutes < MINUTES_IN_AN_HOUR:
        return "less than an hour"
    hours = minutes // MINUTES_IN_AN_HOUR
    if hours < HOURS_IN_A_DAY:
        return counted(hours, "hour")
    return counted(hours // HOURS_IN_A_DAY, "day")


def counted(count: int, thing: str) -> str:
    return f"{count} {thing}" if count == 1 else f"{count} {thing}s"


def event(change: Change) -> Event:
    what = tuple(_approval(change) if _is_approval(change) else _told(change))
    return Event(change.changed_at, person(change.who), what or ("Saved.",))


def _is_approval(change: Change) -> bool:
    return change.table_name == "approvals"


def _approval(change: Change) -> Iterator[str]:
    yield "Gave an approval."
    accepted = change.new_value.get("accepted_reasons")
    for code in accepted if isinstance(accepted, list) else []:
        yield f"Accepted: {reason(str(code))}"


def _told(change: Change) -> Iterator[str]:
    old, new = change.old_value, change.new_value
    if old is None:
        yield "The invoice arrived."
        return
    before, after = old.get("read_values"), new.get("read_values")
    if before != after and isinstance(after, dict):
        yield from _of_the_values(before if isinstance(before, dict) else None, after)
    if new.get("state") not in (old.get("state"), "read"):
        yield f"{state(str(new.get('state')))}."
    if old.get("responsible") != new.get("responsible"):
        responsible = new.get("responsible")
        name = "nobody" if responsible is None else person(f"user {responsible}")
        yield f"Responsible person: {name}."
    because = new.get("rejected_because")
    if because is not None and because != old.get("rejected_because"):
        yield f"Reason: {because}"


def _of_the_values(
    before: dict[str, JsonValue] | None,
    after: dict[str, JsonValue],
) -> Iterator[str]:
    if before is None:
        yield "The values were saved."
        return
    for name, label in HEADER.items():
        if before.get(name) != after.get(name):
            yield _changed(label, before.get(name), after.get(name))
    old, new = _lines(before), _lines(after)
    if len(old) != len(new):
        yield f"Lines: {len(old)} became {len(new)}."
        return
    for number, (was, line) in enumerate(zip(old, new, strict=True), start=1):
        for name, label in CELLS.items():
            if was.get(name) != line.get(name):
                yield _changed(
                    f"Line {number}, {label.lower()}",
                    was.get(name),
                    line.get(name),
                )


def _lines(values: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    lines = values.get("lines")
    found = lines if isinstance(lines, list) else []
    return [line for line in found if isinstance(line, dict)]


def _changed(label: str, before: JsonValue, after: JsonValue) -> str:
    was = "nothing" if before is None else before
    return f"{label}: {was} became {'nothing' if after is None else after}."

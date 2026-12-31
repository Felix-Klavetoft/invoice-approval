from typing import NamedTuple, Protocol
lazy from collections.abc import Mapping
lazy from uuid import UUID

lazy import psycopg

from integration.test_approval import SEES_ALL, costly, supplier_with
from integration.test_matching import ACCOUNT, state_of
from invoice_approval.approval import open_invoice
from invoice_approval.database import transaction
from invoice_approval.records import load_supplier

LANE, ROAD = "2 Kiln Lane", "33 Ash Road"
PEOPLE_NEEDED = 2
TO_FINISH = "That is enough. Approve it once more to finish it."


class Saved(NamedTuple):
    known: frozenset[str]
    has_a_twin: bool = False


NEITHER = Saved(frozenset())
ONLY_LANE = Saved(frozenset([LANE]))
ONLY_ROAD = Saved(frozenset([ROAD]))
BOTH = Saved(frozenset([LANE, ROAD]))
BOTH_AND_A_TWIN = Saved(BOTH.known, has_a_twin=True)

type Step = Saved | int | str

THE_FIRST_AGAIN = ("omar opens", "omar saved")

ROWS: Mapping[str, tuple[Step, ...]] = {
    "nothing changes": (
        *(ONLY_LANE, "omar opens", "vera opens", "omar saved", 1),
        "vera approved",
    ),
    "form to first: the first text is added": (
        *(BOTH, "omar opens", ONLY_LANE, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: one more text is added": (
        *(ONLY_LANE, "omar opens", NEITHER, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: a text is exchanged": (
        *(ONLY_LANE, "omar opens", ONLY_ROAD, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: a text is removed": (
        *(NEITHER, "omar opens", ONLY_LANE, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: the last text is removed": (
        *(ONLY_LANE, "omar opens", BOTH, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: a text is added and removed": (
        *(ONLY_LANE, "omar opens", NEITHER, ONLY_LANE, "omar saved", 1),
        *("vera opens", "vera approved"),
    ),
    "form to first: a reason is added": (
        *(BOTH, "omar opens", BOTH_AND_A_TWIN, "omar refused", 0),
        *(*THE_FIRST_AGAIN, 1, "vera opens", "vera approved"),
    ),
    "form to first: a reason is added and removed": (
        *(BOTH, "omar opens", BOTH_AND_A_TWIN, BOTH, "omar saved", 1),
        *("vera opens", "vera approved"),
    ),
    "first to second: the first text is added": (
        *(BOTH, "omar opens", "vera opens", "omar saved", ONLY_LANE, 0),
        *("vera refused", "vera opens", "vera saved", 1),
        *("omar opens", "omar approved"),
    ),
    "first to second: one more text is added": (
        *(ONLY_LANE, "omar opens", "vera opens", "omar saved", NEITHER, 0),
        *("vera refused", "vera opens", "vera saved", 1),
        *("omar opens", "omar approved"),
    ),
    "first to second: a text is exchanged": (
        *(ONLY_LANE, "omar opens", "vera opens", "omar saved", ONLY_ROAD, 0),
        *("vera refused", "vera opens", "vera saved", 1),
        *("omar opens", "omar approved"),
    ),
    "first to second: a text is removed": (
        *(NEITHER, "omar opens", "vera opens", "omar saved", ONLY_LANE, 1),
        *("vera refused", "vera opens", "vera approved"),
    ),
    "first to second: the last text is removed": (
        *(ONLY_LANE, "omar opens", "vera opens", "omar saved", BOTH, 1),
        *("vera refused", "vera opens", "vera approved"),
    ),
    "first to second: a text is added and removed": (
        *(ONLY_LANE, "omar opens", "vera opens", "omar saved", NEITHER, 0),
        *(ONLY_LANE, 1, "vera approved"),
    ),
    "first to second: a reason is added": (
        *(BOTH, "omar opens", "vera opens", "omar saved", BOTH_AND_A_TWIN, 0),
        *("vera refused", "vera opens", "vera saved", 1),
        *("omar opens", "omar approved"),
    ),
    "first to second: a reason is removed": (
        *(BOTH_AND_A_TWIN, "omar opens", "vera opens", "omar saved", BOTH, 1),
        *("vera refused", "vera opens", "vera approved"),
    ),
    "after both: the reason that only the second saw is removed": (
        *(BOTH, "omar opens", "omar saved", BOTH_AND_A_TWIN),
        *("vera opens", "vera saved", 1, BOTH, 2),
        *("omar opens", "vera opens", "omar approved", "vera refused"),
    ),
    "after both: the text that only the second saw is removed": (
        *(BOTH, "omar opens", "omar saved", ONLY_LANE),
        *("vera opens", "vera saved", 1, BOTH, 2),
        *("vera opens", "omar opens", "vera approved", "omar refused"),
    ),
    "after both: each saw another text, and both are removed": (
        *(ONLY_LANE, "omar opens", "omar saved", ONLY_ROAD),
        *("vera opens", "vera saved", 1, BOTH, 2),
        *("omar opens", "vera opens", "omar approved", "vera refused"),
    ),
    "after both: what one did not see comes back before the end": (
        *(BOTH, "omar opens", "omar saved", ONLY_LANE),
        *("vera opens", "vera saved", 1, BOTH, 2),
        *("vera opens", ONLY_LANE, 1, "vera refused"),
        *("omar opens", "omar approved"),
    ),
}


class Person(Protocol):
    def open(self) -> None: ...

    def approve(self) -> str: ...

    def unknown_texts(self) -> set[str]: ...

    def is_told_to_finish(self) -> bool: ...


def outcome_in(words: str) -> str:
    if "The invoice is approved." in words:
        return "approved"
    if "Your approval is saved." in words:
        return "saved"
    assert "Nothing was saved." in words
    return "refused"


def large_invoice(name: str) -> UUID:
    texts = (f"{name} Ltd", LANE, ROAD)
    _, invoice_id = costly(name, 10_000, invoice_number=name, other_texts=texts)
    return invoice_id


def save(name: str, saved: Saved) -> None:
    supplier = supplier_with(name, ACCOUNT)
    street, town = (text if text in saved.known else None for text in (LANE, ROAD))
    twin = supplier.model_copy(
        update={
            "supplier_number": f"S-{name}-twin",
            "name": f"{name}Ltd" if saved.has_a_twin else f"Not {name} Ltd",
        },
    )
    with transaction("test caller") as connection:
        address = {"street": street, "town": town}
        load_supplier(connection, supplier.model_copy(update=address))
        load_supplier(connection, twin)


def count_approvals(invoice_id: UUID) -> int:
    with transaction("test caller") as connection:
        opened = open_invoice(connection, invoice_id, SEES_ALL)
    assert opened is not None
    assert opened.review is not None
    return len(opened.review.approved_by)


def follow(
    steps: tuple[Step, ...],
    name: str,
    invoice_id: UUID,
    people: Mapping[str, Person],
    admin: psycopg.Connection,
) -> None:
    unknown: set[str] = set()
    is_approved = False
    for step in steps:
        match step:
            case Saved():
                save(name, step)
                unknown = {LANE, ROAD} - step.known
            case int():
                assert count_approvals(invoice_id) == step
            case str():
                who, does = step.split()
                if does == "opens":
                    people[who].open()
                else:
                    assert (step, people[who].approve()) == (step, does)
                    is_approved |= does == "approved"
                if not is_approved:
                    assert people[who].unknown_texts() == unknown
                    is_enough = count_approvals(invoice_id) >= PEOPLE_NEEDED
                    assert people[who].is_told_to_finish() == is_enough
        exports = admin.execute(
            "SELECT count(*) FROM exports WHERE invoice_id = %s",
            [invoice_id],
        ).fetchone()
        assert exports == (int(is_approved),)
    assert state_of(admin, invoice_id) == "approved"

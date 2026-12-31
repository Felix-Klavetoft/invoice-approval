from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
lazy from collections.abc import Iterator
lazy from uuid import UUID

import psycopg
import pytest
lazy from fastapi.testclient import TestClient

from integration.test_approval import SEES_ALL, as_seen, correct, reject, waiting
from integration.test_matching import (
    load,
    match_alone,
    match_while,
    order_of,
    read,
    state_of,
    values,
    wait_until_blocked,
    work_while,
)
from invoice_approval.approval import (
    Approval,
    approve_invoice,
    lock_invoice,
    open_invoice,
)
from invoice_approval.database import DATABASE, ROLE, transaction
from invoice_approval.records import Viewer, load_purchase_order
from invoice_approval.rules import RULES_VERSION
from tests import callers
from tests.callers import ALICE, OMAR

AS_OMAR = Viewer(OMAR, sees_all=False)


@pytest.fixture
def alice() -> Iterator[TestClient]:
    with callers.stand_in_for_microsoft() as address:
        app = callers.live_app(address)
        yield callers.with_token(app, callers.live_token(callers.live_claims()))


def give(connection: psycopg.Connection, name: str, person: UUID | None) -> None:
    load_purchase_order(connection, order_of(name, name, responsible=person))


def responsible_for(admin: psycopg.Connection, invoice_id: UUID) -> UUID | None:
    [(responsible,)] = admin.execute(
        "SELECT responsible FROM invoices WHERE id = %s",
        [invoice_id],
    )
    return responsible


def test_a_waiting_invoice_follows_its_order_to_another_person(
    vera: TestClient,
    omar: TestClient,
    alice: TestClient,
) -> None:
    load("Acacia", responsible=OMAR)
    load("Acacia-2", responsible=OMAR)
    invoice_id, of_another_order = waiting("Acacia", "1"), waiting("Acacia-2", "2")
    path = f"/invoices/{invoice_id}"
    before = omar.get(path).json()

    with transaction("test caller") as connection:
        give(connection, "Acacia", ALICE)

    after = alice.get(path).json()
    waits_for_omar = {each["id"] for each in omar.get("/invoices/waiting").json()}
    assert omar.get(path).status_code == 404
    assert omar.get(f"{path}/pages/1").status_code == 404
    assert str(invoice_id) not in waits_for_omar
    assert str(of_another_order) in waits_for_omar
    assert after["state"] == "waiting_for_person"
    assert after["version"] == before["version"] + 1
    change = after["history"][-1]
    assert change["who"] == "test caller"
    assert change["old_value"]["responsible"] == str(OMAR)
    assert change["new_value"]["responsible"] == str(ALICE)

    with transaction("test caller") as connection:
        give(connection, "Acacia", None)
    assert alice.get(path).status_code == 404
    assert vera.get(path).json()["responsible"] is None


def test_a_decided_invoice_keeps_the_person_it_had(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Balsa", responsible=OMAR)
    approved = read(values("Balsa", "1", quantity=2))
    match_alone(approved)
    rejected = waiting("Balsa", "2")
    reject(omar, rejected, "Never ordered")

    with transaction("test caller") as connection:
        give(connection, "Balsa", ALICE)

    assert state_of(admin, approved) == "approved"
    assert state_of(admin, rejected) == "rejected"
    assert responsible_for(admin, approved) == OMAR
    assert responsible_for(admin, rejected) == OMAR


def test_an_invoice_that_came_before_its_order_gets_the_person_of_the_order(
    admin: psycopg.Connection,
) -> None:
    load("Cedar")
    waits = waiting("Cedar", "1", order_number="PO-Cedar-late")
    comes_now = read(
        values("Cedar", "2").model_copy(update={"order_number": "PO-Cedar-late"}),
    )
    late = order_of("Cedar-late", "Cedar", responsible=OMAR)

    match_while(lambda held: load_purchase_order(held, late), comes_now, admin)

    assert responsible_for(admin, waits) == OMAR
    assert responsible_for(admin, comes_now) == OMAR


def test_an_approval_that_waits_for_the_change_is_refused_like_an_unknown_invoice(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Damson", responsible=OMAR)
    invoice_id = waiting("Damson", "1")
    seen = Approval.model_validate(as_seen(omar, invoice_id))

    decided = work_while(
        lambda held: give(held, "Damson", ALICE),
        lambda held: approve_invoice(held, invoice_id, AS_OMAR, seen),
        admin,
    )

    assert decided is None
    assert state_of(admin, invoice_id) == "waiting_for_person"
    assert responsible_for(admin, invoice_id) == ALICE


def test_a_change_that_waits_for_an_approval_leaves_the_approved_invoice(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Ebony", responsible=OMAR)
    invoice_id, other = waiting("Ebony", "1"), waiting("Ebony", "2")
    seen = Approval.model_validate(as_seen(omar, invoice_id))

    work_while(
        lambda held: approve_invoice(held, invoice_id, AS_OMAR, seen),
        lambda held: give(held, "Ebony", ALICE),
        admin,
    )

    assert state_of(admin, invoice_id) == "approved"
    assert responsible_for(admin, invoice_id) == OMAR
    assert responsible_for(admin, other) == ALICE


def test_an_invoice_that_moves_to_the_order_during_the_change_follows_too(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Fir-1", responsible=OMAR)
    load("Fir-2", responsible=OMAR)
    held_back, moves = waiting("Fir-1", "1"), waiting("Fir-2", "2")
    changing = psycopg.connect(dbname=DATABASE, user=ROLE)

    def change() -> None:
        with changing:
            changing.execute("SELECT set_config('invoicing.caller', 'second', true)")
            give(changing, "Fir-1", ALICE)

    with ThreadPoolExecutor(1) as pool, transaction("reader") as reader:
        with transaction("first") as holder:
            assert lock_invoice(holder, held_back, SEES_ALL) is not None
            work = pool.submit(change)
            wait_until_blocked(admin, changing, holder, work.done)
            moved = correct(vera, moves, order_number="PO-Fir-1")
            assert lock_invoice(reader, moves, SEES_ALL) is not None
        wait_until_blocked(admin, changing, reader, work.done)
        opened = open_invoice(reader, moves, SEES_ALL)
        reader.commit()
        work.result()

    assert moved.status_code == 200
    assert opened is not None
    assert opened.responsible == OMAR
    assert responsible_for(admin, held_back) == ALICE
    assert responsible_for(admin, moves) == ALICE


def test_changes_and_approvals_at_once_all_finish_and_agree(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    name, rounds = "Guava", 5
    load(name, responsible=OMAR)
    invoices = [waiting(name, str(number)) for number in range(4)]
    people = [ALICE, OMAR] * 2
    start = Barrier(len(invoices) + len(people))

    def change(person: UUID) -> None:
        start.wait()
        for _ in range(rounds):
            with transaction("change") as connection:
                give(connection, name, person)

    def approve(invoice_id: UUID) -> set[int]:
        start.wait()
        statuses: set[int] = set()
        for _ in range(rounds):
            opened = omar.get(f"/invoices/{invoice_id}")
            statuses.add(opened.status_code)
            if opened.status_code == 200 and opened.json()["review"]:
                body = {
                    "invoice_version": opened.json()["version"],
                    "purchase_order_version": 1,
                    "supplier_version": 1,
                    "rules_version": RULES_VERSION,
                    "accepted_reasons": opened.json()["review"]["reasons"],
                    "texts_fingerprint": opened.json()["review"]["texts_fingerprint"],
                }
                sent = omar.post(f"/invoices/{invoice_id}/approvals", json=body)
                statuses.add(sent.status_code)
        return statuses

    with ThreadPoolExecutor(len(invoices) + len(people)) as pool:
        changes = [pool.submit(change, person) for person in people]
        answers = [pool.submit(approve, invoice_id) for invoice_id in invoices]
        for each in changes:
            each.result()
        statuses = {status for each in answers for status in each.result()}

    [(of_the_order,)] = admin.execute(
        "SELECT responsible FROM purchase_orders WHERE order_number = %s",
        [f"PO-{name}"],
    )
    waits = [each for each in invoices if state_of(admin, each) != "approved"]
    assert statuses <= {200, 404, 409}
    assert {responsible_for(admin, each) for each in waits} <= {of_the_order}

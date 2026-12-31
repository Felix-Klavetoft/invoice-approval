from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from typing import NamedTuple
lazy from collections.abc import Callable
lazy from uuid import UUID

import psycopg
import pytest
lazy from fastapi.testclient import TestClient

from integration.test_invoices import arrive
from invoice_approval.database import (
    DATABASE,
    ROLE,
    WrongIsolationError,
    transaction,
)
from invoice_approval.matching import (
    Matching,
    match_invoice,
    read_matching,
    save_values,
)
from invoice_approval.records import (
    NotAcceptedError,
    PurchaseOrder,
    PurchaseOrderLine,
    SavedPurchaseOrder,
    SavedSupplier,
    Supplier,
    load_purchase_order,
    load_supplier,
    read_purchase_order,
)
from invoice_approval.rules import (
    RULES_VERSION,
    InvoiceLine,
    InvoiceValues,
    is_picked_for_check,
)
from invoice_approval.sources import save_sources
from status_questions.sample_invoices import sure_sources
from tests.callers import OMAR
lazy from invoice_approval.sources import ValueSources

PRICE = Decimal("4.50")
ACCOUNT = "GB00 TEST 0001"


class Setup(NamedTuple):
    supplier: SavedSupplier
    order: SavedPurchaseOrder


def order_of(name: str, supplier: str, **changes: object) -> PurchaseOrder:
    line = PurchaseOrderLine(
        line_number=1,
        description="Copy paper A4",
        quantity=Decimal(10),
        unit_price=PRICE,
    )
    order = PurchaseOrder(
        order_number=f"PO-{name}",
        supplier_number=f"S-{supplier}",
        currency="GBP",
        lines=(line,),
    )
    return order.model_copy(update=changes)


def load(name: str, **changes: object) -> Setup:
    with transaction("test caller") as connection:
        supplier = load_supplier(
            connection,
            Supplier(
                supplier_number=f"S-{name}",
                name=f"{name} Ltd",
                bank_account=ACCOUNT,
            ),
        )
        order = load_purchase_order(connection, order_of(name, name, **changes))
    return Setup(supplier, order)


def values(name: str, number: str, quantity: int = 10) -> InvoiceValues:
    amount = quantity * PRICE
    line = InvoiceLine(
        description="Copy paper A4",
        quantity=Decimal(quantity),
        unit_price=PRICE,
        amount=amount,
    )
    return InvoiceValues(
        supplier=f"{name} Ltd",
        invoice_number=number,
        order_number=f"PO-{name}",
        date=date(2026, 3, 14),
        currency="GBP",
        lines=(line,),
        tax=Decimal(0),
        total=amount,
        bank_accounts=(ACCOUNT,),
        document_faults=(),
        other_texts=(f"{name} Ltd",),
    )


def read(invoice: InvoiceValues, sources: ValueSources | None = None) -> UUID:
    with transaction("test caller") as connection:
        content = f"{invoice.order_number} {invoice.invoice_number}".encode()
        invoice_id = arrive(connection, content).invoice_id
        save_values(connection, invoice_id, invoice)
        save_sources(connection, invoice_id, sources or sure_sources(invoice))
    return invoice_id


def match_alone(invoice_id: UUID) -> Matching:
    with transaction("matching") as connection:
        matching = match_invoice(connection, invoice_id)
    assert matching is not None
    return matching


def state_of(admin: psycopg.Connection, invoice_id: UUID) -> str:
    [(state,)] = admin.execute(
        "SELECT state::text FROM invoices WHERE id = %s",
        [invoice_id],
    )
    return state


def used(admin: psycopg.Connection, order: SavedPurchaseOrder) -> list[Decimal]:
    rows = admin.execute(
        """
        SELECT uses.quantity FROM purchase_order_line_uses AS uses
        JOIN purchase_order_lines AS lines ON lines.id = purchase_order_line_id
        WHERE purchase_order_id = %s ORDER BY uses.quantity
        """,
        [order.id],
    )
    return [quantity for (quantity,) in rows]


def match_while(
    first: Callable[[psycopg.Connection], object],
    invoice_id: UUID,
    admin: psycopg.Connection,
) -> Matching:
    found = work_while(first, lambda held: match_invoice(held, invoice_id), admin)
    assert found is not None
    return found


def work_while[Answer](
    first: Callable[[psycopg.Connection], object],
    then: Callable[[psycopg.Connection], Answer],
    admin: psycopg.Connection,
) -> Answer:
    def work_second() -> Answer:
        with second:
            second.execute("SELECT set_config('invoicing.caller', 'second', true)")
            return then(second)

    second = psycopg.connect(dbname=DATABASE, user=ROLE)
    with ThreadPoolExecutor(1) as pool:
        with transaction("first") as holder:
            first(holder)
            work = pool.submit(work_second)
            wait_until_blocked(admin, second, holder, work.done)
        return work.result()


def wait_until_blocked(
    admin: psycopg.Connection,
    waiting: psycopg.Connection,
    holder: psycopg.Connection,
    is_done: Callable[[], bool],
) -> None:
    blockers: list[int] = []
    while holder.info.backend_pid not in blockers:
        assert not is_done(), "the second did not wait for the first"
        [(blockers,)] = admin.execute(
            "SELECT pg_blocking_pids(%s)",
            [waiting.info.backend_pid],
        )


def test_an_invoice_goes_through_with_the_versions_it_was_matched_against(
    admin: psycopg.Connection,
    omar: TestClient,
) -> None:
    load("Alder")
    supplier, order = load("Alder", responsible=OMAR)
    invoice_id = read(values("Alder", "A-1", quantity=4))
    hidden = omar.get(f"/invoices/{invoice_id}")

    matching = match_alone(invoice_id)

    assert matching == Matching(
        invoice_version=2,
        purchase_order_id=order.id,
        purchase_order_version=2,
        supplier_id=supplier.id,
        supplier_version=1,
        rules_version=RULES_VERSION,
        reasons=(),
        picked_for_check=is_picked_for_check(invoice_id),
    )
    assert used(admin, order) == [4]
    seen = omar.get(f"/invoices/{invoice_id}").json()
    assert hidden.status_code == 404
    assert [seen["state"], seen["responsible"]] == ["approved", str(OMAR)]
    assert seen["history"][-1]["who"] == "matching"


def test_an_invoice_with_faults_waits_with_every_reason_and_uses_nothing(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Beech", responsible=OMAR)
    invoice_id = read(
        values("Beech", "B-1", quantity=11).model_copy(
            update={"bank_accounts": None, "tax": None},
        ),
    )

    matching = match_alone(invoice_id)

    assert set(matching.reasons) == {
        "tax_missing",
        "bank_account_not_known",
        "not_enough_left",
    }
    assert not matching.picked_for_check
    assert state_of(admin, invoice_id) == "waiting_for_person"
    assert used(admin, order) == []


def test_two_invoices_at_once_cannot_use_the_same_remainder(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Cedar")
    first = read(values("Cedar", "C-1", quantity=6))
    second = read(values("Cedar", "C-2", quantity=6))

    matching = match_while(lambda held: match_invoice(held, first), second, admin)

    assert matching.reasons == ("not_enough_left",)
    assert matching.purchase_order_version == order.version
    assert state_of(admin, first) == "approved"
    assert state_of(admin, second) == "waiting_for_person"
    assert used(admin, order) == [6]


def test_a_transaction_that_cannot_see_a_new_use_is_stopped(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Juniper")
    first = read(values("Juniper", "J-1", quantity=6))
    second = read(values("Juniper", "J-2", quantity=6))
    [line] = order.lines
    fewer = line.model_copy(update={"quantity": Decimal(5)})

    with transaction("test caller") as earlier:
        earlier.rollback()
        earlier.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        earlier.execute("SELECT set_config('invoicing.caller', 'second', true)")
        match_alone(first)
        with pytest.raises(WrongIsolationError, match="repeatable read"):
            match_invoice(earlier, second)
        with pytest.raises(WrongIsolationError, match="repeatable read"):
            load_purchase_order(earlier, order_of("Juniper", "Juniper", lines=(fewer,)))

    assert state_of(admin, second) == "read"
    assert used(admin, order) == [6]


def test_an_order_cannot_be_reduced_below_what_a_matching_just_used(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Larch")
    invoice_id = read(values("Larch", "L-1", quantity=6))
    [line] = order.lines

    def load_quantity(connection: psycopg.Connection, quantity: int) -> int:
        changed = line.model_copy(update={"quantity": Decimal(quantity)})
        sent = order_of("Larch", "Larch", lines=(changed,))
        return load_purchase_order(connection, sent).version

    with pytest.raises(NotAcceptedError, match=r"line 1 .* use 6 of it"):
        work_while(
            lambda held: match_invoice(held, invoice_id),
            lambda held: load_quantity(held, 5),
            admin,
        )
    with (
        pytest.raises(NotAcceptedError, match=r"line 1 .* use 6 of it"),
        transaction("test caller") as connection,
    ):
        load_quantity(connection, 0)

    with transaction("test caller") as connection:
        assert read_purchase_order(connection, order.id) == order
        assert load_quantity(connection, 6) == order.version + 1


def test_an_invoice_that_waits_also_gets_the_responsible_person_of_its_order(
    omar: TestClient,
) -> None:
    load("Maple", responsible=OMAR)
    invoice_id = read(values("Maple", "M-1", quantity=11))

    match_alone(invoice_id)

    seen = omar.get(f"/invoices/{invoice_id}").json()
    assert [seen["state"], seen["responsible"]] == ["waiting_for_person", str(OMAR)]


def test_two_copies_at_once_on_different_orders_give_one_approved(
    admin: psycopg.Connection,
) -> None:
    load("Damson")
    with transaction("test caller") as connection:
        load_purchase_order(connection, order_of("Damson-2", "Damson"))
    first = read(values("Damson", "D/17-a"))
    second = read(
        values("Damson", "d 17 A").model_copy(update={"order_number": "PO-Damson-2"}),
    )

    matching = match_while(lambda held: match_invoice(held, first), second, admin)

    assert matching.reasons == ("possible_duplicate",)
    assert state_of(admin, first) == "approved"
    with (
        transaction("a program that skips the matching") as connection,
        pytest.raises(psycopg.errors.UniqueViolation, match="approved_once"),
    ):
        connection.execute(
            "UPDATE invoices SET state = 'approved' WHERE id = %s",
            [second],
        )


@pytest.mark.parametrize("missing", ["order_number", "supplier"])
def test_a_copy_waits_when_the_first_was_matched_before_its_supplier_was_loaded(
    admin: psycopg.Connection,
    missing: str,
) -> None:
    name = f"Pear {missing}"
    first = read(values(name, "1/7").model_copy(update={missing: None}))
    match_alone(first)
    load(name)

    matching = match_alone(read(values(name, "17")))

    assert state_of(admin, first) == "waiting_for_person"
    assert matching.reasons == ("possible_duplicate",)


def test_the_same_number_from_two_suppliers_with_one_name_is_no_copy(
    admin: psycopg.Connection,
) -> None:
    load("Samphire")
    load("SAMPHIRE")
    first = read(values("Samphire", "17", quantity=11))
    match_alone(first)

    matching = match_alone(read(values("SAMPHIRE", "17")))

    assert state_of(admin, first) == "waiting_for_person"
    assert matching.reasons == ("supplier_uncertain",)


def test_the_address_of_another_supplier_with_the_name_is_not_known() -> None:
    load("Hack-berry")
    with transaction("test caller") as connection:
        load_supplier(
            connection,
            Supplier(
                supplier_number="S-Hackberry",
                name="Hackberry Ltd",
                bank_account="GB00 TEST 0009",
                street="2 Kiln Lane",
            ),
        )
    printed = {
        "supplier": "Hackberry Ltd",
        "other_texts": ("Hackberry Ltd", "2 Kiln Lane"),
    }

    matching = match_alone(read(values("Hack-berry", "1").model_copy(update=printed)))

    assert matching.reasons == ("unknown_text", "supplier_uncertain")


def test_a_copy_waits_for_a_first_one_that_is_matched_while_its_supplier_is_loaded(
    admin: psycopg.Connection,
) -> None:
    first = read(values("Tamarind", "17").model_copy(update={"order_number": None}))
    second = read(values("Tamarind", "17"))

    def match_first_and_load(held: psycopg.Connection) -> None:
        match_invoice(held, first)
        load("Tamarind")

    matching = match_while(match_first_and_load, second, admin)

    assert matching.reasons == ("possible_duplicate",)


def test_an_order_that_changes_during_the_matching_is_matched_as_changed(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Elm")
    invoice_id = read(values("Elm", "E-1"))
    [line] = order.lines
    dearer = line.model_copy(update={"unit_price": Decimal(5)})

    matching = match_while(
        lambda held: load_purchase_order(held, order_of("Elm", "Elm", lines=(dearer,))),
        invoice_id,
        admin,
    )

    assert matching.reasons == ("price_differs",)
    assert matching.purchase_order_version == 2


def match_and_lose_the_connection(admin: psycopg.Connection, invoice_id: UUID) -> None:
    with transaction("matching") as connection:
        assert match_invoice(connection, invoice_id) is not None
        admin.execute(
            "SELECT pg_terminate_backend(%s, 5000)",
            [connection.info.backend_pid],
        )


def test_a_matching_that_stops_halfway_leaves_nothing_and_can_run_again(
    admin: psycopg.Connection,
) -> None:
    _, order = load("Fir")
    invoice_id = read(values("Fir", "F-1"))

    with pytest.raises(psycopg.OperationalError):
        match_and_lose_the_connection(admin, invoice_id)

    assert state_of(admin, invoice_id) == "read"
    assert used(admin, order) == []
    first = match_alone(invoice_id)
    again = match_alone(invoice_id)
    assert first == again
    assert first.reasons == ()
    assert used(admin, order) == [10]


def test_an_invoice_that_is_already_read_keeps_its_values(
    service: psycopg.Connection,
) -> None:
    load("Gean")
    invoice_id = arrive(service, b"read twice").invoice_id
    assert match_invoice(service, invoice_id) is None

    first = values("Gean", "G-1")
    save_values(service, invoice_id, first)
    save_sources(service, invoice_id, sure_sources(first))
    save_values(service, invoice_id, values("Gean", "G-2", quantity=11))

    matching = match_invoice(service, invoice_id)
    assert matching is not None
    assert matching.reasons == ()
    assert matching == read_matching(service, invoice_id)


@pytest.mark.parametrize(
    "removal",
    [
        b"UPDATE invoices SET supplier_id = NULL WHERE id = %s",
        b"UPDATE invoices SET read_values = NULL WHERE id = %s",
    ],
    ids=["supplier", "values"],
)
def test_the_database_approves_nothing_without_a_supplier_and_a_number(
    service: psycopg.Connection,
    removal: bytes,
) -> None:
    supplier, _ = load("Hazel")
    invoice_id = arrive(service, b"not complete").invoice_id
    save_values(service, invoice_id, values("Hazel", "H-1"))
    service.execute(
        "UPDATE invoices SET supplier_id = %s WHERE id = %s",
        [supplier.id, invoice_id],
    )
    service.execute(removal, [invoice_id])

    with pytest.raises(
        psycopg.errors.CheckViolation,
        match="approved_with_supplier_and_number",
    ):
        service.execute(
            "UPDATE invoices SET state = 'approved' WHERE id = %s",
            [invoice_id],
        )

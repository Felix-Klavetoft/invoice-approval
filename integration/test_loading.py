from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient

from integration.test_matching import load, match_alone, read, values, work_while
from invoice_approval.records import (
    PurchaseOrder,
    Supplier,
    load_purchase_order,
    load_supplier,
)
from tests.callers import VERA
lazy from integration.server import Server

type Body = dict[str, object]


def supplier(number: str, bank_account: str = "GB00 TEST 0001") -> Body:
    return {
        "supplier_number": number,
        "name": "Birch Paper Ltd",
        "bank_account": bank_account,
    }


def line(number: int, quantity: str = "10", unit_price: str = "4.50") -> Body:
    return {
        "line_number": number,
        "description": "Copy paper A4",
        "quantity": quantity,
        "unit_price": unit_price,
    }


def order(number: str, supplier_number: str, *lines: Body) -> Body:
    return {
        "order_number": number,
        "supplier_number": supplier_number,
        "currency": "GBP",
        "lines": lines,
    }


ADDRESS: Body = {
    "street": "2 Kiln Lane",
    "town": "ZZ-10002 Sorrel",
    "email": "billing@birch.example",
}
NO_ADDRESS = dict.fromkeys(ADDRESS)


def changes_of(
    connection: psycopg.Connection,
    table: str,
    record_id: str,
) -> list[tuple[object, ...]]:
    return connection.execute(
        """
        SELECT who, old_value, new_value FROM history
        WHERE table_name = %s AND record_id = %s ORDER BY id
        """,
        [table, record_id],
    ).fetchall()


def test_a_new_bank_account_is_saved_with_who_the_old_and_the_new_value(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    first = vera.post("/suppliers", json=supplier("S-1"))
    again = vera.post("/suppliers", json=supplier("S-1"))
    changed = vera.post("/suppliers", json=supplier("S-1", "GB00 TEST 0002"))

    assert [first.status_code, first.json()["version"]] == [200, 1]
    assert again.json() == first.json()
    assert changed.json() == first.json() | {
        "version": 2,
        "bank_account": "GB00 TEST 0002",
    }
    assert changes_of(admin, "suppliers", first.json()["id"]) == [
        (f"user {VERA}", None, first.json()),
        (f"user {VERA}", first.json(), changed.json()),
    ]


@pytest.mark.parametrize(
    ("second_load", "version"),
    [
        ([line(1), line(2)], 1),
        ([line(1, quantity="10.0"), line(2)], 1),
        ([line(1), line(2, unit_price="4.51")], 2),
        ([line(1), line(2), line(3)], 2),
        ([line(1, quantity="0"), line(2, quantity="11"), line(3)], 2),
    ],
    ids=["same", "same number", "changed line", "new line", "several changes"],
)
def test_an_order_gets_one_new_version_for_each_load_that_changes_it(
    vera: TestClient,
    second_load: list[Body],
    version: int,
    request: pytest.FixtureRequest,
) -> None:
    number = f"PO/{request.node.name}"
    vera.post("/suppliers", json=supplier("S-2"))
    first = vera.post("/purchase-orders", json=order(number, "S-2", line(1), line(2)))
    second = vera.post("/purchase-orders", json=order(number, "S-2", *second_load))

    assert [first.status_code, first.json()["version"]] == [200, 1]
    assert [second.status_code, second.json()["version"]] == [200, version]
    if version > 1:
        assert second.json()["lines"] == second_load


def test_an_order_loaded_in_a_savepoint_gets_one_version_for_each_load(
    service: psycopg.Connection,
) -> None:
    def load(*lines: Body) -> int:
        sent = PurchaseOrder.model_validate(order("PO-8", "S-8", *lines))
        return load_purchase_order(service, sent).version

    load_supplier(service, Supplier.model_validate(supplier("S-8")))
    with service.transaction():
        first = load(line(1), line(2))
    service.commit()
    service.execute("SELECT set_config('invoicing.caller', 'test caller', true)")
    with service.transaction(force_rollback=True):
        rolled_back = load(line(1, quantity="7"), line(2, quantity="7"))
    with service.transaction():
        second = load(line(1, quantity="8"), line(2, quantity="8"))

    assert [first, rolled_back, second] == [1, 2, 2]


def test_a_name_keeps_invisible_characters_that_are_not_control_characters(
    vera: TestClient,
) -> None:
    name = "Birch\N{SOFT HYPHEN}Paper\N{ZERO WIDTH SPACE} Ltd"

    saved = vera.post("/suppliers", json=supplier("S-10") | {"name": name})

    assert [saved.status_code, saved.json()["name"]] == [200, name]


def test_amounts_come_back_exactly_as_they_were_sent(vera: TestClient) -> None:
    vera.post("/suppliers", json=supplier("S-3"))
    sent = line(1, quantity="0.1000", unit_price="999999999999.9999")

    saved = vera.post("/purchase-orders", json=order("PO-3", "S-3", sent)).json()

    assert saved["lines"] == [sent]


def test_an_order_keeps_the_responsible_person_of_its_last_load(
    vera: TestClient,
) -> None:
    vera.post("/suppliers", json=supplier("S-9"))
    sent = order("PO-9", "S-9", line(1))
    loads = [sent | {"responsible": str(VERA)}] * 2 + [sent]

    saved = [vera.post("/purchase-orders", json=each).json() for each in loads]

    assert [[each["responsible"], each["version"]] for each in saved] == [
        [str(VERA), 1],
        [str(VERA), 1],
        [None, 2],
    ]


def test_a_refused_order_changes_nothing(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    unknown = vera.post("/purchase-orders", json=order("PO-4", "S-none", line(1)))
    vera.post("/suppliers", json=supplier("S-4"))
    vera.post("/suppliers", json=supplier("S-5"))
    vera.post("/purchase-orders", json=order("PO-4", "S-4", line(1), line(2)))
    shorter = vera.post("/purchase-orders", json=order("PO-4", "S-5", line(1)))
    cancelled = [line(1, quantity="0") | {"line_number": True}, line(2)]
    malformed = vera.post("/purchase-orders", json=order("PO-4", "S-4", *cancelled))

    assert unknown.status_code == 409
    assert unknown.json() == {"detail": "There is no supplier S-none. Load it first."}
    assert shorter.status_code == 409
    assert "already has line 2" in shorter.json()["detail"]
    assert malformed.status_code == 422
    assert admin.execute(
        """
        SELECT purchase_orders.version, supplier_number
        FROM purchase_orders JOIN suppliers ON suppliers.id = supplier_id
        WHERE order_number = 'PO-4'
        """,
    ).fetchall() == [(1, "S-4")]


def test_the_same_new_order_loaded_by_two_at_once_is_saved_once(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    vera.post("/suppliers", json=supplier("S-6"))
    start = Barrier(2)

    def load(_: int) -> Body:
        start.wait()
        return vera.post("/purchase-orders", json=order("PO-6", "S-6", line(1))).json()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(load, range(2))

    assert first == second
    assert len(changes_of(admin, "purchase_orders", str(first["id"]))) == 1


def test_the_service_says_so_when_the_database_does_not_answer(
    vera: TestClient,
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("PGPASSWORD", f"not {server.service_password}")

    answer = vera.post("/suppliers", json=supplier("S-7"))

    assert answer.status_code == 503
    assert answer.json() == {"detail": "The database does not answer."}
    assert "password authentication failed" in caplog.text


def test_a_load_that_keeps_saved_records_adds_the_new_and_leaves_the_rest(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    keep = {"keep_saved": True}
    mine = vera.post("/suppliers", json=supplier("S-11", "GB00 MINE")).json()
    my_order = order("PO-11", "S-11", line(1, quantity="7"))
    mine_too = vera.post("/purchase-orders", json=my_order).json()
    sample = order("PO-11", "S-11", line(1), line(2)) | {"responsible": str(VERA)}

    kept = vera.post("/suppliers", params=keep, json=supplier("S-11"))
    kept_order = vera.post("/purchase-orders", params=keep, json=sample)
    new = vera.post("/suppliers", params=keep, json=supplier("S-12"))
    new_order = sample | {
        "order_number": "PO-12",
        "supplier_number": "S-12",
        "lines": [line(1), line(2)],
    }
    added = vera.post("/purchase-orders", params=keep, json=new_order)

    assert [kept.json(), kept_order.json()] == [mine, mine_too]
    assert len(changes_of(admin, "suppliers", mine["id"])) == 1
    assert len(changes_of(admin, "purchase_orders", mine_too["id"])) == 1
    assert new.json() == new.json() | supplier("S-12")
    assert added.json() == added.json() | new_order


@pytest.mark.parametrize(
    ("mine", "filled_in"),
    [
        ({}, ADDRESS),
        ({"town": "Mine"}, {}),
        ({"bank_account": "GB00 MINE"}, {}),
        ({"name": "Mine"}, {}),
    ],
    ids=["nothing of its own", "a town", "an account", "a name"],
)
def test_a_load_that_keeps_saved_records_fills_in_only_a_missing_address(
    vera: TestClient,
    mine: Body,
    filled_in: Body,
    request: pytest.FixtureRequest,
) -> None:
    sample = supplier(f"S-{request.node.name}")
    saved = vera.post("/suppliers", json=sample | mine).json()

    kept = vera.post("/suppliers", params={"keep_saved": True}, json=sample | ADDRESS)

    assert saved == saved | NO_ADDRESS | mine
    assert kept.json() == saved | filled_in


def test_a_new_address_is_in_the_history_and_leaves_the_version(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    first, with_address, renamed = [
        vera.post("/suppliers", json=supplier("S-14") | changes).json()
        for changes in ({}, ADDRESS, ADDRESS | {"name": "Birch Ltd"})
    ]

    assert with_address == first | ADDRESS
    assert renamed == with_address | {"name": "Birch Ltd", "version": 2}
    assert changes_of(admin, "suppliers", first["id"]) == [
        (f"user {VERA}", None, first),
        (f"user {VERA}", first, with_address),
        (f"user {VERA}", with_address, renamed),
    ]


def test_a_load_that_keeps_saved_records_leaves_what_is_saved_while_it_runs(
    admin: psycopg.Connection,
) -> None:
    mine = Supplier.model_validate(supplier("S-13", "GB00 MINE"))
    my_order = PurchaseOrder.model_validate(order("PO-13", "S-13", line(1)))
    sample = Supplier.model_validate(supplier("S-13"))
    lines = (line(1, quantity="7"), line(2))
    sample_order = PurchaseOrder.model_validate(order("PO-13", "S-13", *lines))

    kept = work_while(
        lambda first: load_supplier(first, mine),
        lambda second: load_supplier(second, sample, keep_saved=True),
        admin,
    )
    kept_order = work_while(
        lambda first: load_purchase_order(first, my_order),
        lambda second: load_purchase_order(second, sample_order, keep_saved=True),
        admin,
    )

    assert [kept.version, kept.bank_account] == [1, "GB00 MINE"]
    assert [kept_order.version, len(kept_order.lines)] == [1, 1]
    assert kept_order.lines[0].quantity == my_order.lines[0].quantity


def test_a_line_that_approved_invoices_use_keeps_its_product(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    paper = line(1)
    pens = line(2) | {"description": "Pens"}
    sent_first = order("PO-Kumquat", "S-Kumquat", paper, pens)
    load("Kumquat", lines=PurchaseOrder.model_validate(sent_first).lines)
    match_alone(read(values("Kumquat", "KU-1")))

    def send(*lines: Body, **params: int) -> tuple[int, Body]:
        sent = order("PO-Kumquat", "S-Kumquat", *lines)
        answer = vera.post("/purchase-orders", params=params, json=sent)
        return answer.status_code, answer.json()

    exchanged = [pens | {"line_number": 1}, paper | {"line_number": 2}]
    corrected = paper | {"description": "Copy paper, A4"}
    refused = "Order PO-Kumquat cannot have line 1 as"
    used = 'Approved invoices already use 10 of it as "Copy paper A4".'

    for params in ({}, {"same_product": 1}):
        assert send(*exchanged, **params) == (
            409,
            {
                "detail": f'{refused} "Pens". {used} That is line 2 in this order.'
                " Send each product with the line number that it already has.",
            },
        )
    for params in ({}, {"same_product": 2}):
        assert send(corrected, pens, **params) == (
            409,
            {
                "detail": f'{refused} "Copy paper, A4". {used} Give another product a'
                " line number of its own. If it is the same product with a corrected"
                " name, send the order to /purchase-orders?same_product=1.",
            },
        )
    assert admin.execute(
        "SELECT version FROM purchase_orders WHERE order_number = 'PO-Kumquat'",
    ).fetchall() == [(1,)]

    unused = pens | {"description": "Pencils"}
    dearer = paper | {"description": "COPY  paper A4", "unit_price": "5.00"}
    for lines, params in (
        ((dearer, unused), {}),
        ((corrected, unused), {"same_product": 1}),
    ):
        status, saved = send(*lines, **params)
        assert (status, saved["lines"]) == (200, list(lines))


def test_an_order_that_approved_invoices_use_keeps_its_supplier_and_currency(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Pomelo")
    vera.post("/suppliers", json=supplier("S-Other"))
    changes: list[Body] = [
        {"supplier_number": "S-Other"},
        {"supplier_number": "S-Other", "currency": "EUR"},
        {"currency": "EUR"},
        {"supplier_number": "S-Pomelo", "currency": "GBP"},
    ]

    def send(change: Body) -> tuple[int, Body]:
        sent = order("PO-Pomelo", "S-Pomelo", line(1)) | change
        answer = vera.post("/purchase-orders", json=sent)
        return answer.status_code, answer.json()

    before = [send(change)[0] for change in changes]
    match_alone(read(values("Pomelo", "PO-1", quantity=1)))
    [(version,)] = admin.execute(
        "SELECT version FROM purchase_orders WHERE order_number = 'PO-Pomelo'",
    )
    *refused, (status, saved) = [send(change) for change in changes]

    used = (
        "Approved invoices already use it with the supplier S-Pomelo and the currency"
        " GBP. Load another order with a number of its own."
    )
    assert before == [200] * len(changes)
    assert refused == [
        (
            409,
            {
                "detail": f"Order PO-Pomelo cannot have the supplier {number} and the"
                f" currency {currency}. {used}",
            },
        )
        for number, currency in (
            ("S-Other", "GBP"),
            ("S-Other", "EUR"),
            ("S-Pomelo", "EUR"),
        )
    ]
    assert (status, saved["version"]) == (200, version)

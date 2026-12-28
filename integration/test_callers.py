from uuid import UUID, uuid4

import pytest
lazy import psycopg
lazy from fastapi import FastAPI
lazy from fastapi.testclient import TestClient

from integration.test_emails import email, invoice_ids, pdf
from integration.test_loading import changes_of, supplier
from tests import callers


@pytest.fixture
def invoice_id(delivery: TestClient) -> UUID:
    sent = email(("invoice.pdf", pdf(str(uuid4()))))
    [[invoice_id]] = invoice_ids(delivery.post("/emails", json=sent))
    return invoice_id


def give_to(admin: psycopg.Connection, invoice_id: UUID, user_id: UUID) -> None:
    admin.execute("SELECT set_config('invoicing.caller', 'test caller', true)")
    admin.execute(
        "UPDATE invoices SET responsible = %s WHERE id = %s",
        [user_id, invoice_id],
    )
    admin.commit()
    admin.execute("SET search_path = invoicing")


def test_the_history_shows_who_made_each_change(
    vera: TestClient,
    admin: psycopg.Connection,
    invoice_id: UUID,
) -> None:
    saved = vera.post("/suppliers", json=supplier("S-who")).json()
    received = vera.get(f"/invoices/{invoice_id}").json()

    [(who, _, _)] = changes_of(admin, "suppliers", saved["id"])
    assert who == f"user {callers.VERA}"
    assert [change["who"] for change in received["history"]] == ["delivery key"]


def test_a_user_sees_an_invoice_only_when_it_is_their_own(
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
    invoice_id: UUID,
) -> None:
    path = f"/invoices/{invoice_id}"
    unknown = omar.get(f"/invoices/{uuid4()}")
    nobodys = omar.get(path)
    give_to(admin, invoice_id, callers.VERA)
    another_users = omar.get(path)
    give_to(admin, invoice_id, callers.OMAR)
    own = omar.get(path)

    assert unknown.status_code == 404
    assert [nobodys.status_code, nobodys.content] == [404, unknown.content]
    assert [another_users.status_code, another_users.content] == [404, unknown.content]
    assert own.status_code == 200
    assert own.json()["responsible"] == str(callers.OMAR)
    assert vera.get(path).json() == own.json()


def test_a_caller_cannot_say_whose_an_invoice_is(
    app: FastAPI,
    omar: TestClient,
    admin: psycopg.Connection,
    invoice_id: UUID,
) -> None:
    path = f"/invoices/{invoice_id}"
    give_to(admin, invoice_id, callers.VERA)
    headers = {"X-User-Id": str(callers.VERA), "oid": str(callers.VERA)}

    asked = omar.get(path, params={"user_id": str(callers.VERA)}, headers=headers)
    with_the_delivery_key = callers.with_delivery_key(app).get(path)

    assert asked.status_code == 404
    assert with_the_delivery_key.status_code == 403


def test_a_person_in_live_mode_sees_their_own_invoice(
    admin: psycopg.Connection,
    invoice_id: UUID,
) -> None:
    path = f"/invoices/{invoice_id}"
    token = callers.live_token(callers.live_claims())

    with callers.stand_in_for_microsoft() as address:
        alice = callers.with_token(callers.live_app(address), token)
        before = alice.get(path)
        give_to(admin, invoice_id, callers.ALICE)
        own = alice.get(path)

    assert before.status_code == 404
    assert own.status_code == 200

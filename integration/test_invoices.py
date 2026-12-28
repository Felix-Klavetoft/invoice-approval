from typing import NamedTuple
from uuid import UUID, uuid4

import psycopg
import pytest
lazy from fastapi.testclient import TestClient

from invoice_approval.database import transaction

PATHS = {
    "received": [],
    "read": ["read"],
    "waiting_for_person": ["waiting_for_person"],
    "approved": ["read", "approved"],
    "rejected": ["waiting_for_person", "rejected"],
    "failed": ["failed"],
}
ALLOWED = {
    ("received", "read"),
    ("received", "waiting_for_person"),
    ("received", "failed"),
    ("read", "waiting_for_person"),
    ("read", "approved"),
    ("read", "failed"),
    ("waiting_for_person", "read"),
    ("waiting_for_person", "approved"),
    ("waiting_for_person", "rejected"),
    ("failed", "received"),
}


SECOND_COPIES = (
    (
        b"INSERT INTO emails (message_id, sender, subject, content_hash)"
        b" SELECT message_id, sender, subject, content_hash FROM emails"
    ),
    b"INSERT INTO documents (content) SELECT content FROM documents",
    (
        b"INSERT INTO attachments"
        b" (email_id, place_in_email, id_in_email, file_name, document_id)"
        b" SELECT email_id, place_in_email, id_in_email, file_name, document_id"
        b" FROM attachments"
    ),
    b"INSERT INTO invoices (document_id) SELECT document_id FROM invoices",
)


class Arrival(NamedTuple):
    email_id: UUID
    document_id: UUID
    invoice_id: UUID


def insert(connection: psycopg.Connection, sql: str, *values: object) -> UUID:
    [(new_id,)] = connection.execute(sql.encode(), values)
    return new_id


def arrive(connection: psycopg.Connection, content: bytes) -> Arrival:
    email_id = insert(
        connection,
        "INSERT INTO emails (message_id, sender, subject, content_hash)"
        " VALUES (%s, 'billing@birch.example', 'Invoice 17', '') RETURNING id",
        f"<{uuid4()}@birch.example>",
    )
    document_id = insert(
        connection,
        "INSERT INTO documents (content) VALUES (%s) RETURNING id",
        content,
    )
    insert(
        connection,
        "INSERT INTO attachments"
        " (email_id, place_in_email, id_in_email, file_name, document_id)"
        " VALUES (%s, 1, '1', 'invoice-17.pdf', %s) RETURNING id",
        email_id,
        document_id,
    )
    invoice_id = insert(
        connection,
        "INSERT INTO invoices (document_id) VALUES (%s) RETURNING id",
        document_id,
    )
    return Arrival(email_id, document_id, invoice_id)


def move(connection: psycopg.Connection, invoice_id: UUID, state: str) -> None:
    connection.execute(
        "UPDATE invoices SET state = %s, rejected_because = %s WHERE id = %s",
        [state, "Never ordered" if state == "rejected" else None, invoice_id],
    )


def test_an_invoice_is_read_with_each_change_in_order(vera: TestClient) -> None:
    with transaction("mail reader") as connection:
        arrival = arrive(connection, b"read with history")
    with transaction("matching") as connection:
        move(connection, arrival.invoice_id, "waiting_for_person")

    answer = vera.get(f"/invoices/{arrival.invoice_id}")

    received: dict[str, object] = {
        "id": str(arrival.invoice_id),
        "version": 1,
        "document_id": str(arrival.document_id),
        "place_in_document": 1,
        "state": "received",
        "responsible": None,
        "rejected_because": None,
    }
    left_out_of_the_answer = {"read_values": None, "supplier_id": None}
    waiting = received | {"version": 2, "state": "waiting_for_person"}
    invoice = answer.json()
    first, second = invoice.pop("history")
    assert answer.status_code == 200
    assert invoice.pop("values") is None
    assert invoice.pop("sources") is None
    assert "document_not_checked" in invoice.pop("review")["reasons"]
    assert invoice == waiting
    assert first.pop("changed_at") < second.pop("changed_at")
    received |= left_out_of_the_answer
    waiting |= left_out_of_the_answer
    assert first == {
        "who": "mail reader",
        "table_name": "invoices",
        "old_value": None,
        "new_value": received,
    }
    assert second == {
        "who": "matching",
        "table_name": "invoices",
        "old_value": received,
        "new_value": waiting,
    }


def test_an_unknown_invoice_is_not_found(vera: TestClient) -> None:
    assert vera.get(f"/invoices/{uuid4()}").status_code == 404


def arrive_with_values(service: psycopg.Connection, content: bytes) -> UUID:
    invoice_id = arrive(service, content).invoice_id
    service.execute(
        """
        WITH supplier AS (
            INSERT INTO suppliers (supplier_number, name, bank_account)
            VALUES ('S-states', 'Birch Paper Ltd', 'GB00 TEST 0001') RETURNING id
        )
        UPDATE invoices SET read_values = '{"invoice_number": "17"}',
            supplier_id = supplier.id
        FROM supplier WHERE invoices.id = %s
        """,
        [invoice_id],
    )
    return invoice_id


@pytest.mark.parametrize("old", PATHS)
@pytest.mark.parametrize("new", PATHS)
def test_an_invoice_only_goes_between_states_that_follow_each_other(
    service: psycopg.Connection,
    old: str,
    new: str,
) -> None:
    invoice_id = arrive_with_values(service, b"states")
    for state in PATHS[old]:
        move(service, invoice_id, state)

    if (old, new) in ALLOWED:
        move(service, invoice_id, new)
    else:
        with pytest.raises(psycopg.errors.CheckViolation, match="cannot go from"):
            move(service, invoice_id, new)


@pytest.mark.parametrize("state", ["approved", "rejected"])
@pytest.mark.parametrize(
    "change",
    [
        b"UPDATE invoices SET read_values = '{}' WHERE id = %s",
        b"UPDATE invoices SET supplier_id = NULL WHERE id = %s",
    ],
    ids=["values", "supplier"],
)
def test_a_decided_invoice_keeps_its_values_and_its_supplier(
    service: psycopg.Connection,
    state: str,
    change: bytes,
) -> None:
    invoice_id = arrive_with_values(service, b"decided")
    for step in PATHS[state]:
        move(service, invoice_id, step)

    with pytest.raises(psycopg.errors.CheckViolation, match=f"{state} cannot change"):
        service.execute(change, [invoice_id])


@pytest.mark.parametrize("reason", [None, "Never ordered"])
def test_an_invoice_has_a_reason_exactly_when_it_is_rejected(
    service: psycopg.Connection,
    reason: str | None,
) -> None:
    invoice_id = arrive(service, b"rejected").invoice_id
    move(service, invoice_id, "waiting_for_person")
    state = "read" if reason else "rejected"

    with pytest.raises(psycopg.errors.CheckViolation, match="rejected_with_a_reason"):
        service.execute(
            "UPDATE invoices SET state = %s, rejected_because = %s WHERE id = %s",
            [state, reason, invoice_id],
        )


def test_the_same_file_or_the_same_email_is_saved_once(
    service: psycopg.Connection,
) -> None:
    arrive(service, b"one file")

    for copy in SECOND_COPIES:
        with pytest.raises(psycopg.errors.UniqueViolation), service.transaction():
            service.execute(copy)

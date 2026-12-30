import time
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any, Self, override
from uuid import UUID, uuid4

import psycopg
import pytest
lazy from fastapi.testclient import TestClient
lazy from httpx2 import Response

from invoice_approval import emails
from invoice_approval.emails import (
    MAX_DOCUMENT_BYTES,
    MAX_REQUEST_BYTES,
    SavedEmail,
    list_refused,
)

type Body = dict[str, object]


def pdf(text: str) -> bytes:
    return f"%PDF-1.7 {text}".encode()


def email(*files: tuple[str, bytes], message_id: str | None = None) -> Body:
    return {
        "message_id": message_id or f"<{uuid4()}@birch.example>",
        "sender": "Birch Paper <billing@birch.example>",
        "subject": "Invoices",
        "attachments": [
            {
                "id_in_email": f"attachment-{place}",
                "file_name": name,
                "content": b64encode(content).decode(),
            }
            for place, (name, content) in enumerate(files, start=1)
        ],
    }


def invoice_ids(answer: Response) -> list[list[UUID]]:
    saved = SavedEmail.model_validate(answer.json())
    return [
        [invoice.id for invoice in attachment.invoices]
        for attachment in saved.attachments
    ]


def rows_in_history(connection: psycopg.Connection) -> int:
    [(count,)] = connection.execute("SELECT count(*) FROM history")
    return count


def test_an_email_is_saved_with_an_invoice_for_each_file_that_is_accepted(
    delivery: TestClient,
    vera: TestClient,
) -> None:
    sent = email(
        ("invoice-1.pdf", pdf("one of two")),
        ("invoice-2.pdf", pdf("two of two")),
        ("copy of invoice-1.pdf", pdf("one of two")),
        ("logo.png", b"\x89PNG"),
        ("late header.pdf", b" " * 1019 + pdf("late")),
        ("later header.pdf", b" " * 1020 + pdf("later")),
        ("huge.pdf", pdf("x" * MAX_DOCUMENT_BYTES)),
        ("../../etc/\x1b[31m\u202efdp.exe", b""),
    )

    answer = delivery.post("/emails", json=sent)

    saved = answer.json()
    first, second, copy, logo, late, *not_accepted = invoice_ids(answer)
    assert answer.status_code == 202
    assert saved["message_id"] == sent["message_id"]
    assert [
        (file["id_in_email"], file["file_name"], file["not_accepted_because"])
        for file in saved["attachments"]
    ] == [
        ("attachment-1", "invoice-1.pdf", None),
        ("attachment-2", "invoice-2.pdf", None),
        ("attachment-3", "copy of invoice-1.pdf", None),
        ("attachment-4", "logo.png", "The file is not a PDF."),
        ("attachment-5", "late header.pdf", None),
        ("attachment-6", "later header.pdf", "The file is not a PDF."),
        ("attachment-7", "huge.pdf", "The file is larger than 10 MB."),
        ("attachment-8", "../../etc/ [31m fdp.exe", "The file is not a PDF."),
    ]
    assert [logo, *not_accepted] == [[], [], [], []]
    assert first == copy
    assert first != second
    for [invoice_id] in (first, second, late):
        assert vera.get(f"/invoices/{invoice_id}").json()["state"] == "received"


def test_the_same_email_again_changes_nothing_and_gets_the_same_answer(
    delivery: TestClient,
    admin: psycopg.Connection,
) -> None:
    sent = email(("invoice.pdf", pdf("again")), ("notes.txt", b"notes"))
    first = delivery.post("/emails", json=sent)
    before = rows_in_history(admin)

    again = delivery.post("/emails", json=sent)
    other = delivery.post(
        "/emails",
        json=email(
            ("invoice.pdf", pdf("other")),
            message_id=str(sent["message_id"]),
        ),
    )

    assert [first.status_code, again.status_code] == [202, 202]
    assert again.json() == first.json()
    assert other.status_code == 409
    assert other.json()["detail"] == (
        f"The e-mail {sent['message_id']} is already saved with another sender, subject"
        " or attachment. Nothing new is saved. To hand in an e-mail that is attached to"
        " it, save that e-mail as a file of its own."
    )
    assert rows_in_history(admin) == before


@pytest.mark.parametrize("field", ["subject", "sender"])
def test_an_email_that_differs_after_the_part_that_is_shown_is_another_email(
    delivery: TestClient,
    field: str,
) -> None:
    sent = email()
    first = delivery.post("/emails", json=sent | {field: "x" * 200 + "approved"})
    other = delivery.post("/emails", json=sent | {field: "x" * 200 + "rejected"})

    assert [first.status_code, other.status_code] == [202, 409]


def test_the_same_file_in_another_email_is_the_same_invoice(
    delivery: TestClient,
) -> None:
    first = delivery.post("/emails", json=email(("invoice.pdf", pdf("forwarded"))))
    second = delivery.post("/emails", json=email(("scan 1.pdf", pdf("forwarded"))))

    assert first.json()["id"] != second.json()["id"]
    assert invoice_ids(first) == invoice_ids(second)


def test_the_same_email_from_several_at_once_is_saved_once(
    delivery: TestClient,
    admin: psycopg.Connection,
) -> None:
    sent = email(("invoice.pdf", pdf("at once")))
    start = Barrier(4)
    before = rows_in_history(admin)

    def send(_: int) -> Response:
        start.wait()
        return delivery.post("/emails", json=sent)

    with ThreadPoolExecutor(4) as pool:
        first, *others = pool.map(send, range(4))

    assert [other.json() for other in others] == [first.json()] * 3
    assert len(invoice_ids(first)[0]) == 1
    assert rows_in_history(admin) - before == len(
        ["emails", "documents", "invoices", "attachments"],
    )


def test_the_same_files_in_another_order_at_once_are_saved_once(
    delivery: TestClient,
) -> None:
    start = Barrier(2)

    def send(files: list[tuple[str, bytes]]) -> Response:
        start.wait()
        return delivery.post("/emails", json=email(*files))

    with ThreadPoolExecutor(2) as pool:
        for attempt in range(10):
            files = [(f"{n}.pdf", pdf(f"order {attempt} {n}")) for n in range(20)]
            answer, other = pool.map(send, [files, files[::-1]])

            assert [answer.status_code, other.status_code] == [202, 202]
            assert invoice_ids(answer) == invoice_ids(other)[::-1]


def test_an_email_whose_saving_was_stopped_halfway_can_be_sent_again(
    delivery: TestClient,
    admin: psycopg.Connection,
) -> None:
    sent = email(("invoice.pdf", pdf("stopped halfway")))
    before = rows_in_history(admin)

    with ThreadPoolExecutor(1) as pool:
        admin.execute("LOCK TABLE documents IN SHARE MODE")
        stopped = pool.submit(delivery.post, "/emails", json=sent)
        deadline = time.monotonic() + 30
        while not admin.execute(
            """
            SELECT pg_terminate_backend(pid) FROM pg_stat_activity
            WHERE usename = 'core_service' AND wait_event_type = 'Lock'
            """,
        ).fetchall():
            assert time.monotonic() < deadline
            admin.execute("SELECT pg_stat_clear_snapshot(), pg_sleep(0.05)")
        assert stopped.result().status_code == 503
        admin.rollback()
    admin.execute("SET search_path = invoicing")
    after_stop = rows_in_history(admin)
    again = delivery.post("/emails", json=sent)

    assert after_stop == before
    assert again.status_code == 202
    assert len(invoice_ids(again)[0]) == 1


def test_a_request_over_the_limit_is_refused(delivery: TestClient) -> None:
    answer = delivery.post("/emails", content=b" " * (MAX_REQUEST_BYTES + 1))

    assert answer.status_code == 413


@pytest.mark.parametrize(
    ("subject", "shown"),
    [
        ("", ""),
        ("Räkning ✓", "Räkning ✓"),
        ("a\r\nb\x00c", "a  b c"),
        ("x" * 1000, "x" * 200),
    ],
)
def test_an_email_is_accepted_whatever_its_subject_is(
    delivery: TestClient,
    subject: str,
    shown: str,
) -> None:
    answer = delivery.post("/emails", json=email() | {"subject": subject})

    assert answer.status_code == 202
    assert answer.json()["subject"] == shown


def test_files_that_were_not_accepted_are_listed_newest_first_with_the_reason(
    delivery: TestClient,
    vera: TestClient,
    omar: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = vera.get("/attachments/not-accepted").json()["count"]
    first = email(("logo.png", b"PNG"), ("fine.pdf", pdf("fine")))
    second = email(("../\x1b[31m\u202e" + "x" * 300, b"text"), ("last.txt", b""))
    saved = [delivery.post("/emails", json=each).json() for each in (first, second)]
    monkeypatch.setattr(emails, "MOST_REFUSED_LISTED", 2)

    newest = vera.get("/attachments/not-accepted").json()
    [last, strange] = newest["attachments"]
    older = vera.get("/attachments/not-accepted", params={"before": strange["id"]})

    assert newest["count"] == before + 3
    assert last["file_name"] == "last.txt"
    assert strange == {
        "id": saved[1]["attachments"][0]["id"],
        "email_id": saved[1]["id"],
        "message_id": second["message_id"],
        "sender": second["sender"],
        "subject": second["subject"],
        "received_at": saved[1]["received_at"],
        "file_name": "../ [31m " + "x" * 191,
        "not_accepted_because": "The file is not a PDF.",
    }
    assert older.json()["attachments"][0]["file_name"] == "logo.png"
    assert omar.get("/attachments/not-accepted").status_code == 403
    assert delivery.get("/attachments/not-accepted").status_code == 403


def test_an_email_that_arrives_during_the_list_is_in_the_count_and_the_files_or_neither(
    delivery: TestClient,
    vera: TestClient,
    service: psycopg.Connection,
) -> None:
    class AnEmailArrivesAfterEachStatement(psycopg.Cursor[Any]):
        @override
        def execute(self, *arguments: Any, **named: Any) -> Self:
            super().execute(*arguments, **named)
            delivery.post("/emails", json=email(("late.txt", b"late")))
            return self

    before = vera.get("/attachments/not-accepted").json()["count"]
    delivery.post("/emails", json=email(("early.txt", b"early")))
    service.cursor_factory = AnEmailArrivesAfterEachStatement

    listed = list_refused(service, None)

    after = vera.get("/attachments/not-accepted").json()["count"]
    assert after > before + 1
    assert listed.count == before + 1
    assert listed.attachments[0].file_name == "early.txt"

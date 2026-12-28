from concurrent.futures import ThreadPoolExecutor
from threading import Event
lazy from pathlib import Path
lazy from uuid import UUID

import httpx2
import pytest
lazy import psycopg
lazy from fastapi import FastAPI
lazy from fastapi.testclient import TestClient

from integration.test_callers import give_to
from integration.test_emails import email, invoice_ids
from invoice_approval import core_service
from tests import callers
from tests.pdf_pages import page, write
lazy from invoice_approval.reading.page_view import PageView

MORE_THAN_THE_THREADS_OF_THE_SERVICE = 45


def page_with(text: str) -> bytes:
    return page(lambda canvas: write(canvas, text))


def hand_in(delivery: TestClient, pdf: bytes) -> UUID:
    [[invoice_id]] = invoice_ids(
        delivery.post("/emails", json=email(("invoice.pdf", pdf))),
    )
    return invoice_id


def test_a_page_is_shown_only_to_who_may_see_the_invoice(
    app: FastAPI,
    delivery: TestClient,
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    invoice_id = hand_in(delivery, page_with("Of Omar"))
    path = f"/invoices/{invoice_id}/pages/1"
    give_to(admin, invoice_id, callers.VERA)
    of_another = omar.get(path)
    give_to(admin, invoice_id, callers.OMAR)
    unknown = omar.get("/invoices/00000000-0000-4000-8000-000000000000/pages/1")
    own = omar.get(path)

    assert [of_another.status_code, unknown.status_code] == [404, 404]
    assert of_another.content == unknown.content
    assert own.status_code == 200
    assert own.json()["image"].startswith("data:image/png;base64,")
    assert [own.json()[name] for name in ("number", "page_count")] == [1, 1]
    assert vera.get(path).json() == own.json()
    assert callers.with_delivery_key(app).get(path).status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/invoices",
        "/invoices/status?invoice_number=17",
        "/invoices/waiting",
        "/invoices/{id}",
        "/invoices/{id}/file",
        "/invoices/{id}/pages/1",
        "/attachments/not-accepted",
    ],
)
def test_no_answer_with_data_may_be_kept_by_the_caller(
    delivery: TestClient,
    vera: TestClient,
    path: str,
) -> None:
    invoice_id = hand_in(delivery, page_with("Kept nowhere"))

    answer = vera.get(path.format(id=invoice_id))

    assert answer.status_code == 200
    assert answer.headers["Cache-Control"] == "no-store"


def test_a_page_that_cannot_be_drawn_or_does_not_exist_says_so(
    delivery: TestClient,
    vera: TestClient,
    omar: TestClient,
) -> None:
    broken = f"/invoices/{hand_in(delivery, b'%PDF-1.7 broken')}/pages"
    whole = f"/invoices/{hand_in(delivery, page_with('One page'))}/pages"

    not_drawn = vera.get(f"{broken}/1")

    assert not_drawn.status_code == 409
    assert not_drawn.json() == {
        "detail": "The page cannot be drawn. The file is not a PDF, or it is broken.",
    }
    assert omar.get(f"{broken}/1").status_code == 404
    assert vera.get(f"{whole}/2").status_code == 404
    assert vera.get(f"{whole}/0").status_code == 422


def test_the_service_draws_two_pages_at_a_time_and_answers_others_meanwhile(
    port: int,
    delivery: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drawing, finish = Event(), Event()
    started: list[int] = []

    def draw_slowly(_pdf: bytes, number: int) -> PageView | None:
        started.append(number)
        drawing.set()
        assert finish.wait(30)
        return None

    monkeypatch.setattr(core_service, "view_page", draw_slowly)
    invoice_id = hand_in(delivery, page_with("Slow"))
    token = callers.local_token("vera", tmp_path)
    path = f"http://127.0.0.1:{port}/invoices/{invoice_id}"
    headers = {"Authorization": f"Bearer {token}"}

    def ask_for_a_page(_: int) -> int:
        return httpx2.get(f"{path}/pages/1", headers=headers, timeout=60).status_code

    count = MORE_THAN_THE_THREADS_OF_THE_SERVICE
    with ThreadPoolExecutor(count) as pool:
        pages = [pool.submit(ask_for_a_page, each) for each in range(count)]
        try:
            assert drawing.wait(30)
            other = httpx2.get(path, headers=headers, timeout=10)
            still_drawn = not any(each.done() for each in pages)
            drawn_at_once = len(started)
        finally:
            finish.set()

    assert other.status_code == 200
    assert still_drawn
    assert drawn_at_once <= 2
    assert len(started) == count
    assert {each.result() for each in pages} == {404}

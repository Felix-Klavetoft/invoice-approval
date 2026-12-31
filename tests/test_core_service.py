import json
import unicodedata
from uuid import uuid4
lazy from pathlib import Path

import pytest
from fastapi.testclient import TestClient
lazy from fastapi import FastAPI

from invoice_approval.approval import Correction
from invoice_approval.core_service import open_transaction
from tests.callers import local_app, local_token, with_delivery_key, with_token

LINE = {
    "line_number": 1,
    "description": "Copy paper A4",
    "quantity": "10",
    "unit_price": "4.50",
}
ORDER = {
    "order_number": "PO-1",
    "supplier_number": "S-1",
    "currency": "GBP",
    "lines": [LINE],
}
TOO_MANY_LINES = [LINE | {"line_number": number} for number in range(1, 1002)]

ATTACHMENT = {"id_in_email": "1", "file_name": "invoice.pdf", "content": "JVBERi0="}
EMAIL = {
    "message_id": "<1@birch.example>",
    "sender": "billing@birch.example",
    "subject": "Invoice",
    "attachments": [ATTACHMENT],
}

VALUES: dict[str, object] = {
    "supplier": "Birch Paper Ltd",
    "invoice_number": "BP-17",
    "order_number": None,
    "date": "2026-03-14",
    "currency": "GBP",
    "lines": [],
    "tax": "0",
    "total": "18.00",
}
CELLS = ("description", "quantity", "unit_price", "amount")
TEXT = "The text"
CONTROL_CHARACTERS = [
    mark for mark in map(chr, range(0x100)) if unicodedata.category(mark) == "Cc"
]


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    app = local_app(tmp_path)
    app.dependency_overrides[open_transaction] = lambda: None
    return app


@pytest.fixture
def vera(app: FastAPI, tmp_path: Path) -> TestClient:
    return with_token(app, local_token("vera", tmp_path))


def test_health_check_answers_ok(app: FastAPI) -> None:
    response = TestClient(app).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "local"}


@pytest.mark.parametrize(
    ("order", "field"),
    [
        (ORDER | {"lines": [LINE | {"unit_price": wrong}]}, "unit_price")
        for wrong in (4.5, 4, "-4.50", "4,50", "1e3", "NaN", "4.50001", "", None)
    ]
    + [
        (ORDER | {"lines": [LINE | {"line_number": True}]}, "line_number"),
        (ORDER | {"lines": [LINE, LINE]}, "lines"),
        (ORDER | {"lines": []}, "lines"),
        (ORDER | {"lines": TOO_MANY_LINES}, "lines"),
        (ORDER | {"currency": "gbp"}, "currency"),
        (ORDER | {"order_number": "PO\u00001"}, "order_number"),
        (ORDER | {"total": "45.00"}, "total"),
    ],
)
def test_an_order_that_cannot_be_read_in_one_way_is_refused(
    vera: TestClient,
    order: dict[str, object],
    field: str,
) -> None:
    response = vera.post("/purchase-orders", json=order)

    assert response.status_code == 422
    assert [error["loc"][-1] for error in response.json()["detail"]] == [field]


@pytest.mark.parametrize(
    ("sent", "malformed", "field"),
    [
        ('"4.50"', "NaN", "unit_price"),
        ('"4.50"', "Infinity", "unit_price"),
        ('"4.50"', "1e309", "unit_price"),
        ('"S-1"', r'"\ud800"', "supplier_number"),
        ('"lines"', r'"\ud800": 1, "lines"', "body"),
    ],
)
def test_an_order_that_cannot_be_repeated_as_json_is_refused(
    vera: TestClient,
    sent: str,
    malformed: str,
    field: str,
) -> None:
    response = vera.post(
        "/purchase-orders",
        content=json.dumps(ORDER).replace(sent, malformed),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert [error["loc"][-1] for error in response.json()["detail"]] == [field]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"message_id": ""}, "message_id"),
        ({"message_id": "<1 2@birch.example>"}, "message_id"),
        ({"message_id": "x" * 901}, "message_id"),
        ({"attachments": [ATTACHMENT] * 51}, "attachments"),
        ({"attachments": [ATTACHMENT | {"content": "%PDF-"}]}, "content"),
        ({"attachments": [ATTACHMENT | {"id_in_email": ""}]}, "id_in_email"),
    ],
)
def test_an_email_outside_the_limits_is_refused(
    app: FastAPI,
    change: dict[str, object],
    field: str,
) -> None:
    response = with_delivery_key(app).post("/emails", json=EMAIL | change)

    assert response.status_code == 422
    assert [error["loc"][-1] for error in response.json()["detail"]] == [field]


@pytest.mark.parametrize(
    ("values", "field"),
    [
        (VALUES | {"total": wrong}, "total")
        for wrong in (18.5, 18, True, "18,00", "NaN", "1_8", "\u0661\u0668")
    ]
    + [(VALUES | {"date": wrong}, "date") for wrong in (0, "0", "1999-12-31")]
    + [
        ({name: VALUES[name] for name in VALUES if name != "tax"}, "tax"),
        (VALUES | {"document_faults": []}, "document_faults"),
        (VALUES | {"lines": [dict.fromkeys(CELLS)] * 1001}, "lines"),
    ],
)
def test_a_correction_that_cannot_be_read_in_one_way_is_refused(
    vera: TestClient,
    values: dict[str, object],
    field: str,
) -> None:
    response = vera.post(
        f"/invoices/{uuid4()}/corrections",
        json={"invoice_version": 3, "values": values},
    )

    assert response.status_code == 422
    assert {error["loc"][2] for error in response.json()["detail"]} == {field}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/suppliers", {"supplier_number": "S-1", "name": TEXT, "bank_account": "1"}),
        ("/purchase-orders", ORDER | {"lines": [LINE | {"description": TEXT}]}),
        (
            f"/invoices/{uuid4()}/corrections",
            {"invoice_version": 3, "values": VALUES | {"supplier": TEXT}},
        ),
        (
            f"/invoices/{uuid4()}/corrections",
            {
                "invoice_version": 3,
                "values": VALUES
                | {"lines": [dict.fromkeys(CELLS) | {"description": TEXT}]},
            },
        ),
        (f"/invoices/{uuid4()}/rejections", {"invoice_version": 3, "reason": TEXT}),
    ],
    ids=["supplier", "order line", "correction", "corrected line", "rejection"],
)
def test_a_text_with_a_control_character_inside_is_refused(
    vera: TestClient,
    path: str,
    body: dict[str, object],
) -> None:
    def answer(mark: str) -> int:
        text = json.dumps(f"Birch{mark}s")
        written = json.dumps(body).replace(json.dumps(TEXT), text)
        return vera.post(path, content=written).status_code

    assert {answer(mark) for mark in CONTROL_CHARACTERS} == {422}


def test_an_empty_text_in_a_correction_is_a_value_that_the_invoice_lacks() -> None:
    def correction_with(nothing: str | None) -> Correction:
        line = dict.fromkeys(CELLS, nothing)
        values = dict.fromkeys(VALUES, nothing) | {"lines": [line]}
        return Correction.model_validate({"invoice_version": 3, "values": values})

    assert correction_with("") == correction_with(None)

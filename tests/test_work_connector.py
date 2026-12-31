import json
from contextlib import nullcontext
from typing import Any
from unittest.mock import Mock
from uuid import uuid4
lazy from collections.abc import Iterator

import pytest
import yaml
from fastapi import HTTPException
from fastapi.testclient import TestClient
lazy from fastapi import FastAPI
lazy from httpx2 import Response

from invoice_approval import core_service
from invoice_approval.approval import EARLIEST_DATE
from invoice_approval.emails import MAX_REQUEST_BYTES
from invoice_approval.records import NotAcceptedError
from invoice_approval.sign_in import SCOPE
from invoice_approval.status_agent.files import TOOLS
from tests import callers
from tests.test_microsoft_files import (
    CONNECTOR,
    ROOT,
    check_answer,
    operations,
    read,
    shape,
)

type Json = dict[str, Any]

WORK = read(ROOT / "microsoft" / "connectors" / "work.swagger.json")
OPERATIONS = operations(WORK)
LEFT_OUT = {
    ("/healthz", "get"),
    ("/emails", "post"),
    ("/invoices/{invoice_id}/file", "get"),
    ("/attachments/not-accepted", "get"),
}
NOTHING_READ: Json = dict.fromkeys(
    ("supplier", "invoice_number", "order_number", "date", "currency", "tax", "total"),
    "",
)
BODIES: dict[str, Json] = {
    "CorrectInvoice": {"invoice_version": 1, "values": NOTHING_READ | {"lines": []}},
    "ApproveInvoice": {
        "invoice_version": 1,
        "purchase_order_version": 1,
        "supplier_version": 1,
        "rules_version": 1,
        "accepted_reasons": [],
        "texts_fingerprint": "",
    },
    "RejectInvoice": {"invoice_version": 1, "reason": "Never ordered"},
}


@pytest.fixture(scope="module")
def microsoft() -> Iterator[str]:
    with callers.stand_in_for_microsoft() as address:
        yield address


@pytest.fixture
def core(microsoft: str, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "9")
    return callers.live_app(microsoft)


def in_connector(path: str, method: str) -> Json:
    return WORK["paths"][path][method]


def test_the_connector_has_the_operations_for_working_with_invoices(
    core: FastAPI,
) -> None:
    assert set(OPERATIONS) == set(operations(core.openapi())) - LEFT_OUT


@pytest.mark.parametrize("name", TOOLS)
def test_a_tool_in_the_agents_files_is_an_operation_of_the_connector(name: str) -> None:
    file = ROOT / "microsoft" / "agent" / "actions" / f"{name}.mcs.yml"
    tool = yaml.safe_load(file.read_text(encoding="utf-8"))
    operation = in_connector(TOOLS[name].path, "get")
    inputs = {
        field["propertyName"]: field["shouldPromptUser"]
        for field in tool.get("inputs", [])
    }

    assert operation["operationId"] == tool["action"]["operationId"]
    assert inputs == {
        field["name"]: field["required"] for field in operation["parameters"]
    }


def optional_text(schema: Json) -> Json:
    return {
        key: value
        for key, value in schema.items()
        if key not in {"can be null", "format"}
    }


def empty_text_for_null(schema: Json) -> Json:
    if schema.pop("can be an empty text", False):
        del schema["can be null"]
        for only_for_a_filled_text in ("format", "minLength", "pattern"):
            schema.pop(only_for_a_filled_text, None)
    for field in schema.get("properties", {}).values():
        empty_text_for_null(field)
    if "items" in schema:
        empty_text_for_null(schema["items"])
    return schema


@pytest.mark.parametrize(("path", "method"), OPERATIONS)
def test_an_operation_takes_the_fields_of_the_core(
    core: FastAPI,
    path: str,
    method: str,
) -> None:
    description = core.openapi()
    operation = description["paths"][path][method]
    taken: dict[str, tuple[str, bool, Json]] = {}
    for field in operation.get("parameters", []):
        schema = shape(field["schema"], description)
        if field["in"] == "query":
            schema = optional_text(schema)
        taken[field["name"]] = (field["in"], field["required"], schema)
    if "requestBody" in operation:
        sent = operation["requestBody"]["content"]["application/json"]["schema"]
        schema = empty_text_for_null(shape(sent, description))
        taken["body"] = ("body", True, schema)
    described: dict[str, tuple[str, bool, Json]] = {}
    for field in in_connector(path, method)["parameters"]:
        inline = {key: value for key, value in field.items() if key != "required"}
        name = "body" if field["in"] == "body" else field["name"]
        schema = shape(field.get("schema", inline), WORK)
        described[name] = (field["in"], field["required"], schema)

    assert described == taken


@pytest.mark.parametrize(("path", "method"), OPERATIONS)
def test_an_operation_answers_with_the_fields_of_the_core(
    core: FastAPI,
    path: str,
    method: str,
) -> None:
    description = core.openapi()
    answered = description["paths"][path][method]["responses"]["200"]
    in_core = answered["content"]["application/json"]["schema"]
    described = in_connector(path, method)["responses"]["200"]["schema"]
    expected = shape(in_core, description)
    if path == "/invoices/{invoice_id}":
        change = expected["properties"]["history"]["items"]
        fields = change["properties"]
        assert fields.pop("old_value") == {"type": "object", "can be null": True}
        assert fields.pop("new_value") == {"type": "object"}
        change["required"] = [name for name in change["required"] if name in fields]

    assert shape(described, WORK) == expected


@pytest.mark.parametrize(("path", "method"), OPERATIONS)
def test_an_operation_describes_the_errors_of_the_core(
    core: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    method: str,
) -> None:
    operation = in_connector(path, method)
    url = path.format(invoice_id=uuid4(), number=1)
    query = {"invoice_number": "17"} if path == "/invoices/status" else {}
    body = BODIES.get(operation["operationId"])
    claims = callers.live_claims() | {"roles": ["Invoices.Read", "Invoices.Approve"]}
    person = callers.with_token(core, callers.live_token(claims))

    def answer(client: TestClient, content: str | bytes = json.dumps(body)) -> Response:
        return client.request(method, url, params=query, content=content)

    def answer_when(fault: Exception) -> Response:
        def fail(_who: str) -> None:
            raise fault

        monkeypatch.setattr(core_service, "transaction", fail)
        return answer(person)

    answers = [
        answer(TestClient(core)),
        answer(callers.with_delivery_key(core)),
        answer(person),
    ]
    if body is not None:
        answers.append(answer(person, b" " * (MAX_REQUEST_BYTES + 1)))
    if "{invoice_id}" in path:
        answers.append(answer_when(HTTPException(404, "There is no such invoice.")))
    if body is not None or "{number}" in path:
        answers.append(answer_when(NotAcceptedError("It has changed.")))
    if "422" in core.openapi()["paths"][path][method]["responses"]:
        opened = Mock(return_value=nullcontext(Mock()))
        monkeypatch.setattr(core_service, "transaction", opened)
        wrong = path.format(invoice_id="x", number=0)
        answers.append(person.request(method, wrong, params={"state": "x"}))

    responses = operation["responses"]
    assert set(responses) == {"200"} | {str(each.status_code) for each in answers}
    for each in answers:
        check_answer(each, responses, WORK)


def test_a_decision_with_an_unknown_field_is_refused_in_both(core: FastAPI) -> None:
    in_core = core.openapi()["components"]["schemas"]
    line = in_core["CorrectedValues"]["properties"]["lines"]["items"]

    assert line["additionalProperties"] is False
    assert WORK["definitions"]["CorrectedLine"]["additionalProperties"] is False
    for name in ("Correction", "CorrectedValues", "Approval", "Rejection"):
        assert in_core[name]["additionalProperties"] is False
        assert WORK["definitions"][name]["additionalProperties"] is False


def test_both_descriptions_name_the_first_date_that_a_correction_can_have(
    core: FastAPI,
) -> None:
    for definitions in (core.openapi()["components"]["schemas"], WORK["definitions"]):
        date = definitions["CorrectedValues"]["properties"]["date"]
        assert f"not before {EARLIEST_DATE}" in date["description"]


def test_the_errors_have_the_fields_that_the_delivery_connector_describes() -> None:
    for name in ("Problem", "WrongFields"):
        assert WORK["definitions"][name] == CONNECTOR["definitions"][name]


def test_a_person_signs_in_with_the_scope_of_the_core() -> None:
    [(name, security)] = WORK["securityDefinitions"].items()
    [scope] = security["scopes"]

    assert (security["type"], security["flow"]) == ("oauth2", "accessCode")
    assert WORK["security"] == [{name: [scope]}]
    assert scope == f"api://YOUR-CORE-APP-ID/{SCOPE}"
    address = "https://login.microsoftonline.com/YOUR-TENANT-ID/oauth2/v2.0"
    assert security["authorizationUrl"] == f"{address}/authorize"
    assert security["tokenUrl"] == f"{address}/token"
    for path, method in OPERATIONS:
        assert "security" not in in_connector(path, method)

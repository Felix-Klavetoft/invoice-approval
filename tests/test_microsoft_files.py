import json
import re
from collections import ChainMap
from pathlib import Path
from typing import Any, NamedTuple
from uuid import uuid4
lazy from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
lazy from fastapi import FastAPI
lazy from httpx2 import Response

from invoice_approval.core_service import open_transaction
from invoice_approval.emails import MAX_REQUEST_BYTES
from invoice_approval.records import NotAcceptedError
from tests import callers

ROOT = Path(__file__).parents[1]
FLOW = ROOT / "microsoft" / "flow"
DESCRIPTION = ROOT / "docs" / "flow.md"
WORK_CONNECTOR = ROOT / "docs" / "work-connector.md"
POWER_APP = ROOT / "docs" / "power-app.md"
APP_FILES = list((ROOT / "microsoft" / "app").rglob("*.*"))
FILES = [path for path in (ROOT / "microsoft").rglob("*.json") if path.is_file()]

type Json = dict[str, Any]


class Problem(BaseModel):
    detail: str


class WrongFields(BaseModel):
    detail: list[Json]


def read(path: Path) -> Json:
    return json.loads(path.read_text(encoding="utf-8"))


LOCAL = read(FLOW / "local" / "deliver-email" / "workflow.json")["definition"]
POWER_AUTOMATE = read(FLOW / "power-automate.json")["properties"]["definition"]
CONNECTOR = read(ROOT / "microsoft" / "connectors" / "delivery.swagger.json")


def table(heading: str, document: Path = DESCRIPTION) -> list[list[str]]:
    text = document.read_text(encoding="utf-8")
    section = text.partition(f"\n## {heading}\n")[2].partition("\n## ")[0]
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    return [[cell.strip(" `") for cell in row.strip("|").split(" | ")] for row in rows]


class Step(NamedTuple):
    branch: str
    after: Json
    does: Json


def steps(definition: Json) -> dict[str, Step]:
    def inside(branch: str, actions: Json) -> Iterator[tuple[str, Step]]:
        for name, action in actions.items():
            does = {
                key: value
                for key, value in action.items()
                if key not in {"actions", "else", "runAfter"}
            }
            yield name, Step(branch, action["runAfter"], does)
            yield from inside(f"{name}: yes", action.get("actions", {}))
            otherwise = action.get("else", {}).get("actions", {})
            yield from inside(f"{name}: no", otherwise)

    triggers = definition["triggers"].items()
    return {name: Step("", {}, does) for name, does in triggers} | dict(
        inside("", definition["actions"]),
    )


def test_each_step_of_one_flow_is_in_the_table_beside_its_step_in_the_other() -> None:
    rows = table("The steps")
    local, power_automate = steps(LOCAL), steps(POWER_AUTOMATE)

    assert [row[0] for row in rows] == list(local)
    assert [row[1] for row in rows] == list(power_automate)


def test_the_steps_run_in_the_same_order_and_under_the_same_condition() -> None:
    other_name = {row[0]: row[1] for row in table("The steps")}
    power_automate = steps(POWER_AUTOMATE)

    for name, step in steps(LOCAL).items():
        other = power_automate[other_name[name]]
        condition, colon, answer = step.branch.partition(": ")
        assert other.branch == other_name.get(condition, "") + colon + answer
        assert other.after == {other_name[n]: how for n, how in step.after.items()}


def test_the_steps_do_the_same_with_the_email() -> None:
    local, power_automate = steps(LOCAL), steps(POWER_AUTOMATE)
    over_http = local["Hand_in_the_email"].does["inputs"]
    with_connector = power_automate["Hand_in_the_email"].does["inputs"]

    for name in ("Has_attachments", "List_the_attachments"):
        assert local[name].does == power_automate[name].does
    assert with_connector["retryPolicy"] == over_http["retryPolicy"]
    assert with_connector["parameters"] == {
        f"email/{field}": value for field, value in over_http["body"].items()
    }


def test_outlook_starts_one_run_for_each_email_with_its_files() -> None:
    [trigger] = POWER_AUTOMATE["triggers"].values()

    assert trigger["splitOn"] == "@triggerOutputs()?['body/value']"
    assert trigger["inputs"]["parameters"]["includeAttachments"] is True


def test_the_flow_fills_in_every_field_of_the_connectors_operation() -> None:
    power_automate = steps(POWER_AUTOMATE)
    handed_in = power_automate["Hand_in_the_email"].does["inputs"]
    listed = power_automate["List_the_attachments"].does["inputs"]["select"]
    [operation] = CONNECTOR["paths"]["/emails"].values()
    [body] = operation["parameters"]
    definitions = CONNECTOR["definitions"]

    assert handed_in["host"]["operationId"] == operation["operationId"]
    assert handed_in["parameters"].keys() == {
        f"{body['name']}/{field}" for field in definitions["Email"]["required"]
    }
    assert listed.keys() == set(definitions["Attachment"]["required"])


COMPARED = (
    "type",
    "format",
    "pattern",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "maxItems",
    "uniqueItems",
    "enum",
    "required",
)


NOTHING: Json = {
    "can be null": {"type": "null"},
    "can be an empty text": {"type": "string", "enum": [""]},
}


def one_of(kinds: list[Json]) -> Json:
    if len(kinds) == 1:
        return kinds[0]
    [kind] = {kind["type"] for kind in kinds}
    if kind == "object":
        fields = [kind["properties"] for kind in kinds]
        return {"type": kind, "properties": dict(ChainMap(*fields))}
    return {"type": kind, "enum": [choice for kind in kinds for choice in kind["enum"]]}


def shape(schema: Json, description: Json) -> Json:
    if "$ref" in schema:
        found = description
        for name in schema["$ref"].removeprefix("#/").split("/"):
            found = found[name]
        return shape(found, description)
    if "anyOf" in schema:
        kinds = [shape(kind, description) for kind in schema["anyOf"]]
        filled = [kind for kind in kinds if kind not in NOTHING.values()]
        nothing = {name: True for name, kind in NOTHING.items() if kind in kinds}
        return one_of(filled) | nothing
    same = {key: schema[key] for key in COMPARED if key in schema}
    if "const" in schema:
        same["enum"] = [schema["const"]]
    if "exclusiveMinimum" in schema:
        same["minimum"] = schema["exclusiveMinimum"] + 1
    if schema.get("contentEncoding") == "base64":
        same["format"] = "byte"
    if schema.get("x-nullable"):
        same["can be null"] = True
    if "items" in schema:
        same["items"] = shape(schema["items"], description)
    if "properties" in schema:
        same["properties"] = {
            name: shape(field, description)
            for name, field in schema["properties"].items()
        }
    return same


def check_answer(answer: Response, responses: Json, description: Json) -> None:
    described = responses[str(answer.status_code)]
    if answer.headers["Content-Type"] != "application/json":
        assert "schema" not in described
        return
    detail = shape(described["schema"], description)["properties"]["detail"]
    if detail["type"] == "string":
        Problem.model_validate_json(answer.content)
        return
    problems = WrongFields.model_validate_json(answer.content).detail
    required = set(detail["items"]["required"])
    described_fields = detail["items"]["properties"].keys()
    assert all(required <= problem.keys() for problem in problems)
    assert all(problem.keys() <= described_fields for problem in problems)


def operations(description: Json) -> list[tuple[str, str]]:
    return [
        (path, method)
        for path, methods in description["paths"].items()
        for method in methods
    ]


@pytest.fixture
def core() -> FastAPI:
    app = callers.live_app("http://127.0.0.1:9")
    app.dependency_overrides[open_transaction] = lambda: None
    return app


def test_the_connector_has_only_the_operation_of_the_delivery_key(
    core: FastAPI,
) -> None:
    delivery = callers.with_delivery_key(core)

    def answer(operation: tuple[str, str]) -> int:
        path, method = operation
        filled = path.format(invoice_id=uuid4(), number=1)
        return delivery.request(method, filled).status_code

    answers = {operation: answer(operation) for operation in operations(core.openapi())}

    [in_connector] = operations(CONNECTOR)
    assert answers.pop(in_connector) == 422
    assert answers.pop(("/healthz", "get")) == 200
    assert set(answers.values()) == {403}


def test_the_connector_sends_the_key_where_the_core_reads_it(core: FastAPI) -> None:
    [(name, security)] = CONNECTOR["securityDefinitions"].items()
    client = TestClient(core)

    with_key = client.post("/emails", headers={security["name"]: callers.DELIVERY_KEY})
    without_key = client.post("/emails")

    assert (security["type"], security["in"]) == ("apiKey", "header")
    assert CONNECTOR["security"] == [{name: []}]
    assert [with_key.status_code, without_key.status_code] == [422, 401]


def test_the_connector_has_the_fields_of_the_core(core: FastAPI) -> None:
    description = core.openapi()
    in_core = description["paths"]["/emails"]["post"]
    in_connector = CONNECTOR["paths"]["/emails"]["post"]
    sent = in_core["requestBody"]["content"]["application/json"]["schema"]
    answered = in_core["responses"]["202"]["content"]["application/json"]["schema"]
    [body] = in_connector["parameters"]

    assert shape(body["schema"], CONNECTOR) == shape(sent, description)
    assert shape(in_connector["responses"]["202"]["schema"], CONNECTOR) == shape(
        answered,
        description,
    )
    for name in ("Email", "Attachment"):
        core_fields = description["components"]["schemas"][name]
        fields = CONNECTOR["definitions"][name]
        assert fields["additionalProperties"] == core_fields["additionalProperties"]


def test_the_connector_has_the_errors_of_the_core(core: FastAPI) -> None:
    email: Json = {"message_id": "1", "sender": "", "subject": "", "attachments": []}
    delivery = callers.with_delivery_key(core)

    def answer_when(fault: Exception) -> Response:
        def fail() -> None:
            raise fault

        core.dependency_overrides[open_transaction] = fail
        return delivery.post("/emails", json=email)

    answers = [
        TestClient(core).post("/emails", json=email),
        delivery.post("/emails", json={}),
        delivery.post("/emails", json=email | {"message_id": ""}),
        delivery.post("/emails", content=b" " * (MAX_REQUEST_BYTES + 1)),
        answer_when(NotAcceptedError("Already saved.")),
        answer_when(psycopg.OperationalError()),
    ]

    responses = CONNECTOR["paths"]["/emails"]["post"]["responses"]
    assert {str(answer.status_code) for answer in answers} | {"202"} == set(responses)
    for answer in answers:
        check_answer(answer, responses, CONNECTOR)


def test_no_file_names_a_real_address_or_id() -> None:
    for path in FILES:
        text = path.read_text(encoding="utf-8")
        addresses = set(re.findall(r"https?://[^/\"]+", text))
        ids = re.findall(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", text.lower())
        assert addresses <= {
            "https://schema.management.azure.com",
            "https://login.microsoftonline.com",
        }
        assert ids == []
    for path in (ROOT / "microsoft" / "connectors").iterdir():
        assert read(path)["host"].endswith(".example")


def test_every_file_has_a_label() -> None:
    rows = table("The files") + table("The file", WORK_CONNECTOR)
    rows += table("The files", POWER_APP)
    labels = {row[0]: row[1] for row in rows}

    assert labels.keys() == {
        path.relative_to(ROOT).as_posix() for path in FILES + APP_FILES
    }
    assert set(labels.values()) <= {
        "Ran",
        "Ran with a stand-in",
        "Checked only as a file",
    }

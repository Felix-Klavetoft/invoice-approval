import json
import os
import re
from functools import partial
from pathlib import Path
lazy from collections.abc import Iterator
lazy from uuid import UUID

import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient

from integration.power_fx import ROOT, WORK, running_power_fx
from integration.test_approval import waiting
from integration.test_callers import give_to
from integration.test_matching import load, state_of, values
from integration.test_pages import hand_in, page_with
from tests import callers
from tests.callers import OMAR, VERA
lazy from integration.power_fx import PowerFx

TOOLS = os.environ.get("POWER_FX_TOOLS")
FIND = "Work.getinvoicesinvoicesget"
STATUS = "Work.getstatusinvoicesstatusget"
WAITING = "Work.getwaitinginvoicesinvoiceswaitingget"

NOTHING_READ = """{
    supplier: "", invoice_number: "", order_number: "", date: "", currency: "",
    lines: [], tax: "", total: ""
}"""

pytestmark = pytest.mark.skipif(
    not TOOLS,
    reason="POWER_FX_TOOLS names no folder from integration/power-fx/install.sh",
)
run = partial(running_power_fx, Path(TOOLS or "").resolve())


@pytest.fixture
def connector(port: int, tmp_path: Path) -> Iterator[PowerFx]:
    token = callers.local_token("omar", tmp_path)
    with run(f"http://127.0.0.1:{port}", token) as connector:
        yield connector


def decisions(invoice_id: UUID, version: int) -> list[str]:
    return [
        f'Work.CorrectInvoice("{invoice_id}", {version}, {NOTHING_READ})',
        f'Work.ApproveInvoice("{invoice_id}", {version}, 1, 1, 1, [], "")',
        f'Work.RejectInvoice("{invoice_id}", {version}, "Never ordered")',
    ]


def correct_tax(invoice_id: UUID, tax: str) -> str:
    text = (ROOT / "docs" / "work-connector.md").read_text(encoding="utf-8")
    [documented] = re.findall(r"^With\(.*?^}\)\)$", text, re.DOTALL | re.MULTILINE)
    formula = documented.replace("INVOICE-ID", str(invoice_id))
    return formula.replace('values.tax & ""', f'"{tax}"')


def test_the_package_supports_every_operation(connector: PowerFx) -> None:
    paths = json.loads(WORK.read_text(encoding="utf-8"))["paths"].values()
    in_file = [each["operationId"] for path in paths for each in path.values()]

    assert sorted(connector.operations) == sorted(in_file)


def test_a_person_lists_and_opens_a_waiting_invoice(
    connector: PowerFx,
    omar: TestClient,
) -> None:
    load("Work-1", responsible=OMAR)
    invoice_id = waiting("Work-1", "W-1", tax=None)

    listed = {row["id"]: row for row in connector.value(f"{WAITING}()")}
    opened = connector.value(f'Work.OpenInvoice("{invoice_id}")')

    in_core = omar.get(f"/invoices/{invoice_id}").json()
    names = ("supplier", "invoice_number", "order_number", "currency", "total")
    of_listed = {name: listed[str(invoice_id)][name] for name in names}
    assert of_listed == {name: in_core["values"][name] for name in names}
    assert listed[str(invoice_id)]["reasons"] == in_core["review"]["reasons"]
    assert opened["version"] == in_core["version"]
    assert opened["values"]["date"].startswith(in_core["values"]["date"])
    assert opened["values"]["lines"] == in_core["values"]["lines"]
    assert opened["values"]["tax"] is None
    assert opened["sources"]["total"] == in_core["sources"]["total"]
    for name in ("reasons", "acceptable_reasons", "can_only_be_rejected"):
        assert opened["review"][name] == in_core["review"][name]


def test_a_page_comes_as_the_image_of_the_core(
    connector: PowerFx,
    omar: TestClient,
    delivery: TestClient,
    admin: psycopg.Connection,
) -> None:
    invoice_id = hand_in(delivery, page_with("Seen through the connector"))
    give_to(admin, invoice_id, OMAR)

    page = connector.value(f'Work.ShowPage("{invoice_id}", 1)')

    assert page["image"].startswith("data:image/png;base64,")
    assert page == omar.get(f"/invoices/{invoice_id}/pages/1").json()


def test_a_correction_can_leave_a_value_empty_and_then_fill_it_in(
    connector: PowerFx,
    omar: TestClient,
) -> None:
    load("Work-2", responsible=OMAR)
    invoice_id = waiting("Work-2", "W-2", tax=None, document_faults=())
    before = omar.get(f"/invoices/{invoice_id}").json()["values"]

    left_empty = connector.value(correct_tax(invoice_id, ""))
    between = omar.get(f"/invoices/{invoice_id}").json()
    filled_in = connector.value(correct_tax(invoice_id, "0"))
    after = omar.get(f"/invoices/{invoice_id}").json()

    assert left_empty["state"] == "waiting_for_person"
    assert between["values"] == before
    assert between["review"]["reasons"] == ["tax_missing"]
    assert filled_in["state"] == "approved"
    assert after["values"] == before | {"tax": "0"}
    assert after["sources"]["tax"] == {"corrected_by": f"user {OMAR}"}


def test_a_missing_date_and_cell_stay_missing_in_a_correction(
    connector: PowerFx,
    omar: TestClient,
) -> None:
    load("Work-8", responsible=OMAR)
    [line] = values("Work-8", "W-8").lines
    invoice_id = waiting(
        "Work-8",
        "W-8",
        date=None,
        lines=(line.model_copy(update={"description": None}),),
        tax=None,
        document_faults=(),
    )
    before = omar.get(f"/invoices/{invoice_id}").json()["values"]

    corrected = connector.value(correct_tax(invoice_id, "0"))

    after = omar.get(f"/invoices/{invoice_id}").json()
    assert corrected["state"] == "waiting_for_person"
    assert after["values"] == before | {"tax": "0"}
    assert {"date_missing", "line_value_missing"} <= set(after["review"]["reasons"])


def test_an_approval_names_what_the_person_saw(
    connector: PowerFx,
    omar: TestClient,
) -> None:
    load("Work-3", responsible=OMAR)
    invoice_id = waiting("Work-3", "W-3")

    approved = connector.value(
        f"""
        With(Work.OpenInvoice("{invoice_id}"), Work.ApproveInvoice(
            id, version, review.purchase_order.version, review.supplier.version,
            review.rules_version, review.reasons, review.texts_fingerprint
        ))
        """,
    )

    assert approved["state"] == "approved"
    history = omar.get(f"/invoices/{invoice_id}").json()["history"]
    assert history[-1]["who"] == f"user {OMAR}"


def test_a_rejection_keeps_the_reason(connector: PowerFx, omar: TestClient) -> None:
    load("Work-4", responsible=OMAR)
    invoice_id = waiting("Work-4", "W-4")
    version = omar.get(f"/invoices/{invoice_id}").json()["version"]

    rejected = connector.value(
        f'Work.RejectInvoice("{invoice_id}", {version}, "Never ordered")',
    )

    assert rejected["state"] == "rejected"
    after = omar.get(f"/invoices/{invoice_id}").json()
    assert after["rejected_because"] == "Never ordered"


def test_a_decision_about_an_old_version_is_refused(
    connector: PowerFx,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Work-5", responsible=OMAR)
    invoice_id = waiting("Work-5", "W-5")
    version = omar.get(f"/invoices/{invoice_id}").json()["version"]

    errors = [connector.error(each) for each in decisions(invoice_id, version - 1)]

    assert all("409 (Conflict)" in error for error in errors)
    assert state_of(admin, invoice_id) == "waiting_for_person"


def test_an_invoice_of_another_person_is_refused(
    connector: PowerFx,
    omar: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Work-6", responsible=VERA)
    invoice_id = waiting("Work-6", "W-6")
    version = vera.get(f"/invoices/{invoice_id}").json()["version"]

    listed = connector.value(f"{WAITING}()")
    errors = [
        connector.error(each)
        for each in (
            f'Work.OpenInvoice("{invoice_id}")',
            f'Work.ShowPage("{invoice_id}", 1)',
            *decisions(invoice_id, version),
        )
    ]

    assert str(invoice_id) not in {row["id"] for row in listed}
    assert connector.value(f'{STATUS}("W-6")')["count"] == 0
    assert all("404 (Not Found)" in error for error in errors)
    assert state_of(admin, invoice_id) == "waiting_for_person"
    assert omar.get(f"/invoices/{invoice_id}").status_code == 404


def test_the_agents_operations_find_invoices_and_their_history(
    connector: PowerFx,
) -> None:
    load("Work-7", responsible=OMAR)
    invoice_id = waiting("Work-7", "W-7")

    found = connector.value(
        f"""{FIND}({{
            supplier: "Work-7 Ltd", state: "waiting_for_person",
            issued_from: "2026-03-14", issued_to: "2026-03-14"
        }})""",
    )
    later = connector.value(
        f'{FIND}({{supplier: "Work-7 Ltd", issued_from: "2026-03-15"}})',
    )
    status = connector.value(f'{STATUS}("W-7")')

    assert [invoice["id"] for invoice in found["invoices"]] == [str(invoice_id)]
    assert later["count"] == 0
    [invoice] = status["invoices"]
    assert invoice["history"][-1]["what"] == "waiting_for_person"


def test_a_person_without_a_valid_sign_in_gets_nothing(port: int) -> None:
    with run(f"http://127.0.0.1:{port}", "not-a-token") as connector:
        error = connector.error(f"{WAITING}()")

    assert "401 (Unauthorized)" in error

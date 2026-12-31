import json
import logging
import os
from base64 import b64encode
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from uuid import uuid4
lazy from collections.abc import Callable, Generator, Iterator

import pytest
import uvicorn
lazy import psycopg
lazy from fastapi import FastAPI
lazy from fastapi.testclient import TestClient

from integration.logic_apps import LOCAL, running_workflow, until
from integration.test_approval import approve, correct
from integration.test_emails import pdf, rows_in_history
from integration.test_status_agent import call, empty
from invoice_approval import export
from invoice_approval.core_service import Mode, create_app
from invoice_approval.emails import MAX_DOCUMENT_BYTES
from invoice_approval.processing.__main__ import main as process_invoices
from invoice_approval.sample_invoices.answers import SampleAnswers
from invoice_approval.sample_invoices.folder import write_sample_set
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS
from invoice_approval.sample_invoices.model import BUYER
from invoice_approval.sample_invoices.sample_set import make_sample_set
from invoice_approval.sign_in import SignIn
from invoice_approval.status_agent.__main__ import main as answer_question
from simulated_foundry.contents import read_folder
from simulated_foundry.mistakes import Mistake, MistakeKind
from simulated_foundry.service import KEY as FOUNDRY_KEY
from simulated_foundry.service import Behavior, make_service
from tests import callers
from tests.callers import OMAR, VERA
from tests.foundry_stand_in import serve
from tests.gateway_stand_in import KEY as GATEWAY_KEY
from tests.gateway_stand_in import completion, gateway_stand_in
lazy from integration.logic_apps import Json, Workflow
lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers
lazy from invoice_approval.sample_invoices.sample_set import Sample

TOOLS = os.environ.get("LOGIC_APPS_RUNTIME")

pytestmark = pytest.mark.skipif(
    not TOOLS,
    reason="LOGIC_APPS_RUNTIME names no folder from trials/logic-apps/install.sh",
)


@pytest.fixture(scope="module")
def workflow(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Workflow]:
    work = tmp_path_factory.mktemp("flow")
    tools = Path(TOOLS or "").resolve()
    with running_workflow(tools, work, callers.DELIVERY_KEY) as workflow:
        yield workflow


@contextmanager
def running_core(app: FastAPI, port: int) -> Generator[None]:
    config = uvicorn.Config(app, host=LOCAL, port=port, log_config=None)
    server = uvicorn.Server(config)
    thread = Thread(target=server.run)
    thread.start()
    try:
        until(lambda: server.started or None, 10, lambda: "The core did not start.")
        yield
    finally:
        server.should_exit = True
        thread.join()


def outlook_email(*files: tuple[str, bytes]) -> Json:
    return {
        "id": f"AAMk{uuid4().hex}=",
        "internetMessageId": f"<{uuid4()}@birch.example>",
        "from": "billing@birch.example",
        "subject": "Invoices",
        "attachments": [
            {
                "id": f"AAMk{uuid4().hex}=",
                "name": name,
                "contentType": "application/octet-stream",
                "contentBytes": b64encode(content).decode(),
            }
            for name, content in files
        ],
    }


def test_an_email_with_two_invoices_is_handed_in_with_its_ids(
    workflow: Workflow,
    app: FastAPI,
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    largest = pdf("two of two in the flow").ljust(MAX_DOCUMENT_BYTES)
    files = [("faktura å 1.pdf", pdf("one of two in the flow")), ("2.pdf", largest)]
    sent = outlook_email(*files)

    with running_core(app, workflow.core_port):
        run_id = workflow.send(sent)
        assert workflow.finished(run_id) == "Succeeded"

    answer = workflow.answer(run_id)
    saved = answer["body"]
    assert answer["statusCode"] == 202
    assert [saved[name] for name in ("message_id", "sender", "subject")] == [
        sent["internetMessageId"],
        "billing@birch.example",
        "Invoices",
    ]
    assert [file["id_in_email"] for file in saved["attachments"]] == [
        file["id"] for file in sent["attachments"]
    ]
    for (name, content), file in zip(files, saved["attachments"], strict=True):
        [invoice] = file["invoices"]
        [(in_database,)] = admin.execute(
            "SELECT content FROM documents WHERE id = %s",
            [file["document_id"]],
        )
        assert file["file_name"] == name
        assert in_database == content
        assert vera.get(f"/invoices/{invoice['id']}").json()["state"] == "received"


def test_the_same_email_twice_gives_one_invoice(
    workflow: Workflow,
    app: FastAPI,
    admin: psycopg.Connection,
) -> None:
    sent = outlook_email(("invoice.pdf", pdf("twice in the flow")))

    with running_core(app, workflow.core_port):
        first = workflow.send(sent)
        assert workflow.finished(first) == "Succeeded"
        before = rows_in_history(admin)
        again = workflow.send(sent)
        assert workflow.finished(again) == "Succeeded"

    assert workflow.answer(again)["body"] == workflow.answer(first)["body"]
    assert rows_in_history(admin) == before


def test_a_file_that_is_not_a_pdf_is_named_in_the_answer(
    workflow: Workflow,
    app: FastAPI,
) -> None:
    sent = outlook_email(
        ("logo.png", b"\x89PNG"),
        ("invoice.pdf", pdf("beside a logo in the flow")),
    )

    with running_core(app, workflow.core_port):
        run_id = workflow.send(sent | {"subject": None})
        assert workflow.finished(run_id) == "Succeeded"

    saved = workflow.answer(run_id)["body"]
    logo, invoice = saved["attachments"]
    assert saved["subject"] == ""
    assert logo["not_accepted_because"] == "The file is not a PDF."
    assert logo["invoices"] == []
    assert len(invoice["invoices"]) == 1


def test_an_email_that_comes_first_without_its_files_is_handed_in_with_them(
    workflow: Workflow,
    app: FastAPI,
) -> None:
    sent = outlook_email(("invoice.pdf", pdf("late files in the flow")))

    with running_core(app, workflow.core_port):
        without_files = workflow.send(sent | {"attachments": []})
        assert workflow.finished(without_files) == "Succeeded"
        with_files = workflow.send(sent)
        assert workflow.finished(with_files) == "Succeeded"

    assert workflow.hand_in(without_files)["status"] == "Skipped"
    assert workflow.answer(with_files)["statusCode"] == 202


def test_an_email_is_handed_in_when_the_core_and_its_database_are_back(
    workflow: Workflow,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = outlook_email(("invoice.pdf", pdf("core down in the flow")))

    run_id = workflow.send(sent)
    workflow.failed_tries(run_id, 1)
    with monkeypatch.context() as patch:
        patch.setenv("PGPORT", "9")
        with running_core(app, workflow.core_port):
            codes = workflow.failed_tries(run_id, 2)
    with running_core(app, workflow.core_port):
        assert workflow.finished(run_id) == "Succeeded"

    assert codes == ["BadRequest", "ServiceUnavailable"]
    assert workflow.answer(run_id)["statusCode"] == 202


def test_a_wrong_delivery_key_stops_the_flow_after_one_try(
    workflow: Workflow,
    app: FastAPI,
    caplog: pytest.LogCaptureFixture,
) -> None:
    check = app.state.sign_in.token_check
    other_key = create_app(Mode.LOCAL, SignIn(check, uuid4().hex))
    sent = outlook_email(("invoice.pdf", pdf("wrong key in the flow")))

    with (
        caplog.at_level(logging.WARNING),
        running_core(
            other_key,
            workflow.core_port,
        ),
    ):
        run_id = workflow.send(sent)
        status = workflow.finished(run_id)

    hand_in = workflow.hand_in(run_id)
    refusals = [record.message for record in caplog.records]
    assert status == "Failed"
    assert hand_in["code"] == "Unauthorized"
    assert "retryHistory" not in hand_in
    assert refusals.count("Refused a wrong delivery key") == 1


def test_the_delivery_key_is_not_in_the_run_history_or_the_log(
    workflow: Workflow,
    app: FastAPI,
) -> None:
    with running_core(app, workflow.core_port):
        run_id = workflow.send(outlook_email(("invoice.pdf", pdf("secret key"))))
        assert workflow.finished(run_id) == "Succeeded"

    hand_in = workflow.hand_in(run_id)
    shown = [str(hand_in), str(workflow.answer(run_id)), workflow.log.read_text()]
    assert hand_in["inputsLink"].keys() == {"contentSize", "secureData"}
    assert not [text for text in shown if callers.DELIVERY_KEY in text]


@pytest.fixture
def core_address(workflow: Workflow, app: FastAPI) -> Iterator[str]:
    with running_core(app, workflow.core_port):
        yield f"http://{LOCAL}:{workflow.core_port}"


@pytest.fixture
def samples(
    vera: TestClient,
    admin: psycopg.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Sample, ...]]:
    empty(admin)
    two = make_sample_set(1, 2, DEVELOPMENT_LAYOUTS)
    for supplier in two.suppliers:
        body: Json = {
            "supplier_number": supplier.number,
            "name": supplier.name,
            "bank_account": supplier.bank_account,
            "street": supplier.street,
            "town": supplier.town,
            "email": supplier.email,
        }
        assert vera.post("/suppliers", json=body).is_success
    for order, person in zip(two.purchase_orders, (OMAR, VERA), strict=True):
        body = {
            "order_number": order.number,
            "supplier_number": order.supplier_number,
            "currency": order.currency,
            "responsible": str(person),
            "lines": [
                {
                    "line_number": number,
                    "description": line.description,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                }
                for number, line in enumerate(order.lines, start=1)
            ],
        }
        assert vera.post("/purchase-orders", json=body).is_success
    write_sample_set(two, tmp_path / "samples")
    wrong_date = Mistake("0001.pdf", "InvoiceDate", MistakeKind.WRONG_VALUE)
    contents = read_folder(tmp_path / "samples", [wrong_date])
    with serve(make_service(contents, Behavior())) as url:
        monkeypatch.setenv("READING_FOUNDRY_ENDPOINT", url)
        monkeypatch.setenv("READING_FOUNDRY_KEY", FOUNDRY_KEY)
        yield two.samples


@pytest.fixture
def ask(
    core_address: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Callable[[str, str], str]:
    def ask_as(user: str, number: str) -> str:
        choice = completion(call("show_invoice", invoice_number=number))
        with gateway_stand_in(lambda _: choice) as gateway:
            monkeypatch.setenv("READING_GATEWAY_URL", gateway.url)
            monkeypatch.setenv("READING_GATEWAY_KEY", GATEWAY_KEY)
            monkeypatch.setenv("CORE_URL", core_address)
            monkeypatch.setenv("CORE_TOKEN", callers.local_token(user, tmp_path))
            capsys.readouterr()
            answer_question([f"What is the status of {number}?"])
        return capsys.readouterr().out

    return ask_as


def printed(sample: Sample) -> InvoiceAnswers:
    assert isinstance(sample.answers, SampleAnswers)
    return sample.answers.invoice


def described(invoice: InvoiceAnswers) -> str:
    return (
        f'"{invoice.invoice_number.value}", "{invoice.supplier.value}",'
        f" issued {invoice.date.value}, total {invoice.total.value} EUR."
        " State: approved."
    )


def test_the_parts_fit_together_from_an_email_to_an_answer_about_its_invoices(
    workflow: Workflow,
    omar: TestClient,
    samples: tuple[Sample, ...],
    ask: Callable[[str, str], str],
    tmp_path: Path,
) -> None:
    of_omar, of_vera = map(printed, samples)
    exports = tmp_path / "exports"
    exports.mkdir()

    run_id = workflow.send(
        outlook_email(*((sample.answers.file, sample.pdf) for sample in samples)),
    )
    assert workflow.finished(run_id) == "Succeeded"
    [[waits], [through]] = [
        file["invoices"] for file in workflow.answer(run_id)["body"]["attachments"]
    ]
    own = ["--own-name", BUYER.name, "--own-address", f"{BUYER.street}, {BUYER.town}"]
    process_invoices([*own, "--reader", "foundry"])
    export.main([str(exports)])
    before_the_decision = [path.name for path in exports.iterdir()]
    reasons = omar.get(f"/invoices/{waits['id']}").json()["review"]["reasons"]
    corrected = correct(omar, waits["id"], date=of_omar.date.value.isoformat())
    approved = approve(omar, waits["id"])
    export.main([str(exports)])
    about_waits = ask("omar", of_omar.invoice_number.value)
    about_through = ask("vera", of_vera.invoice_number.value)
    refused = ask("omar", of_vera.invoice_number.value)

    assert before_the_decision == [f"{through['id']}.json"]
    assert reasons == ["unknown_text", "date_missing", "total_too_large"]
    assert corrected.json()["state"] == "waiting_for_person"
    assert approved.json()["state"] == "approved"
    for invoice, right in ((waits, of_omar), (through, of_vera)):
        written = json.loads((exports / f"{invoice['id']}.json").read_text())
        assert written["invoice_number"] == right.invoice_number.value
        assert written["date"] == right.date.value.isoformat()
        assert written["total"] == str(right.total.value)
    assert described(of_omar) in about_waits
    assert f"approved, by user {OMAR}" in about_waits
    assert described(of_vera) in about_through
    assert "approved, by processing" in about_through
    assert refused == (
        f'Invoices with the number "{of_vera.invoice_number.value}":'
        " none that you may see.\n"
    )

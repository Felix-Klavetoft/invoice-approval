import json
import os
import re
from contextlib import ExitStack
from functools import partial
from pathlib import Path
lazy from collections.abc import Callable, Iterator
lazy from uuid import UUID

import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient

from integration.power_app import PowerApp
from integration.power_fx import running_power_fx
from integration.test_approval import correct, costly, waiting
from integration.test_approval_table import (
    ROWS,
    TO_FINISH,
    follow,
    large_invoice,
    outcome_in,
)
from integration.test_callers import give_to
from integration.test_invoices import arrive, move
from integration.test_matching import load, match_alone, state_of, values
from integration.test_pages import hand_in
from invoice_approval.confidence import Confidence
from invoice_approval.database import transaction
from invoice_approval.matching import save_values
from invoice_approval.rules import DocumentFault
from invoice_approval.sources import OnThePage, save_sources
from status_questions.sample_invoices import sure_sources
from tests import callers
from tests.callers import OMAR, VERA
from tests.pdf_pages import page, write
lazy from tests.pdf_pages import PdfCanvas

TOOLS = os.environ.get("POWER_FX_TOOLS")

pytestmark = pytest.mark.skipif(
    not TOOLS,
    reason="POWER_FX_TOOLS names no folder from integration/power-fx/install.sh",
)
run = partial(running_power_fx, Path(TOOLS or "").resolve())

ROWS_IN_THE_APP = (
    "form to first: a text is exchanged",
    "form to first: a reason is added",
    "first to second: a text is exchanged",
    "first to second: a text is removed",
    "after both: the text that only the second saw is removed",
)

FORM = {
    "ValueInput",
    "DescriptionInput",
    "QuantityInput",
    "UnitPriceInput",
    "AmountInput",
    "RemoveLine",
    "SaveCorrection",
    "AddLine",
    "LeaveCorrection",
}

type OpenApp = Callable[[str], PowerApp]


@pytest.fixture
def open_app(port: int, tmp_path: Path) -> Iterator[OpenApp]:
    with ExitStack() as programs:

        def open_for(user: str) -> PowerApp:
            token = callers.local_token(user, tmp_path)
            program = run(f"http://127.0.0.1:{port}", token)
            return PowerApp(programs.enter_context(program))

        yield open_for


def two_pages(name: str) -> bytes:
    def draw(canvas: PdfCanvas) -> None:
        write(canvas, f"{name}, page one")
        canvas.showPage()
        write(canvas, f"{name}, page two")

    return page(draw)


def open_invoice(app: PowerApp, number: str) -> None:
    listed = [
        app.sees("WaitingNumber", row) for row in range(1, app.rows("WaitingList") + 1)
    ]
    app.click("OpenInvoice", listed.index(number) + 1)
    assert app.screen == "InvoiceScreen"


def tick_every_reason(app: PowerApp) -> None:
    for row in range(1, app.rows("ReasonList") + 1):
        app.tick("AcceptReason", row)


def test_a_person_corrects_and_approves_an_invoice(
    open_app: OpenApp,
    omar: TestClient,
    delivery: TestClient,
) -> None:
    load("App-1", responsible=OMAR)
    invoice_id = hand_in(delivery, two_pages("App-1"))
    read = values("App-1", "A-1", quantity=6).model_copy(
        update={
            "tax": None,
            "document_faults": None,
            "other_texts": ("VOID", "Phone 01632 960 001"),
        },
    )
    unsure = OnThePage(places=(), confidence=Confidence.LOW)
    sources = sure_sources(read).model_copy(update={"invoice_number": unsure})
    with transaction("test caller") as connection:
        save_values(connection, invoice_id, read)
        save_sources(connection, invoice_id, sources)
    match_alone(invoice_id)
    path = f"/invoices/{invoice_id}"

    app = open_app("omar")
    app.look_at_everything()
    open_invoice(app, "A-1")
    app.look_at_everything()

    assert app.sees("InvoiceTitle") == "Invoice A-1"
    assert app.sees("InvoiceState") == "Waits for a person"
    assert app.sees("ValueNote", 2) == "low confidence"
    assert app.sees("UnknownTexts") == (
        "Text that the program does not know: “VOID”, “Phone 01632 960 001”"
    )
    assert app.sees("PageNumberInvoice") == "Page 1 of 2"
    assert (
        app.sees("PageImageInvoice", what="Image")
        == (omar.get(f"{path}/pages/1").json()["image"])
    )
    assert not app.can_use("Approve")

    app.click("PageButtonInvoice", 2)

    assert (
        app.sees("PageImageInvoice", what="Image")
        == (omar.get(f"{path}/pages/2").json()["image"])
    )

    app.click("Correct")
    app.look_at_everything()
    app.write("ValueInput", "0", row=6)
    app.click("AddLine")
    app.write("DescriptionInput", "Not on the invoice", row=2)
    app.click("RemoveLine", 2)
    app.click("AddLine")
    app.click("SaveCorrection")

    corrected = omar.get(path).json()
    assert corrected["values"]["tax"] == "0"
    assert corrected["values"]["lines"] == [
        {
            "description": "Copy paper A4",
            "quantity": "6",
            "unit_price": "4.50",
            "amount": "27.00",
        },
    ]
    assert app.screen == "InvoiceScreen"
    assert app.sees("MessageOnInvoice") == "Your correction is saved."

    tick_every_reason(app)
    app.click("Approve")

    approved = omar.get(path).json()
    assert approved["state"] == "approved"
    assert approved["history"][-1]["who"] == f"user {OMAR}"
    assert app.sees("MessageOnInvoice") == "The invoice is approved."
    assert app.sees("InvoiceState") == "Approved"
    assert not app.can_use("Reject")


def test_a_correction_leaves_a_missing_date_and_an_empty_cell_missing(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-11", responsible=OMAR)
    [line] = values("App-11", "A-11", quantity=6).lines
    lines = (line.model_copy(update={"quantity": None}),)
    invoice_id = waiting("App-11", "A-11", date=None, lines=lines)
    app = open_app("omar")
    open_invoice(app, "A-11")

    assert app.sees("ValueText", 4) == "Missing"
    app.click("Correct")
    app.write("ValueInput", "1.00", row=6)
    app.click("SaveCorrection")

    corrected = omar.get(f"/invoices/{invoice_id}").json()
    assert corrected["state"] == "waiting_for_person"
    assert corrected["values"]["tax"] == "1.00"
    assert corrected["values"]["date"] is None
    assert corrected["values"]["lines"][0]["quantity"] is None
    assert {"date_missing", "line_value_missing"} <= set(corrected["review"]["reasons"])


def test_a_person_fills_in_an_invoice_without_values(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-12", responsible=OMAR)
    with transaction("test caller") as connection:
        invoice_id = arrive(connection, b"App-12 not readable").invoice_id
        connection.execute(
            "UPDATE invoices SET responsible = %s WHERE id = %s",
            [OMAR, invoice_id],
        )
        move(connection, invoice_id, "waiting_for_person")
    app = open_app("omar")
    app.look_at_everything()
    open_invoice(app, "No number")
    app.look_at_everything()
    assert app.sees("InvoiceTitle") == "Invoice without a number"

    app.click("Correct")
    written = ("App-12 Ltd", "A-12", "PO-App-12", "1899-12-30", "GBP", "0", "27.00")
    for row, text in enumerate(written, start=1):
        app.write("ValueInput", text, row=row)
    app.click("SaveCorrection")

    assert "and not before 2000-01-01" in app.sees("MessageOnCorrection")
    assert omar.get(f"/invoices/{invoice_id}").json()["values"] is None

    app.write("ValueInput", "2026-03-14", row=4)
    app.click("SaveCorrection")

    assert app.sees("MessageOnInvoice") == "Your correction is saved."
    corrected = omar.get(f"/invoices/{invoice_id}").json()["values"]
    assert corrected["date"] == "2026-03-14"
    assert corrected["lines"] == []


def test_a_person_rejects_an_invoice_with_a_reason(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-2", responsible=OMAR)
    invoice_id = waiting("App-2", "A-2")
    app = open_app("omar")
    open_invoice(app, "A-2")

    assert not app.can_use("Reject")
    app.write("RejectReason", 'Never ordered, "wrong" address')
    app.click("Reject")

    rejected = omar.get(f"/invoices/{invoice_id}").json()
    assert rejected["rejected_because"] == 'Never ordered, "wrong" address'
    assert app.sees("MessageOnInvoice") == "The invoice is rejected."
    assert app.sees("InvoiceState") == (
        'Rejected, because: Never ordered, "wrong" address'
    )
    app.click("ToWaiting")
    assert app.screen == "WaitingScreen"
    assert app.sees("MessageOnList") == ""


def test_a_large_total_needs_two_people(
    open_app: OpenApp,
    admin: psycopg.Connection,
) -> None:
    _, invoice_id = costly("App-3", 10_000, invoice_number="A-3")
    said: list[str] = []
    for person in ("vera", "omar"):
        app = open_app(person)
        open_invoice(app, "A-3")
        assert "2 different people have to approve" in app.sees("DecideHelp")
        assert not app.can_use("Approve")
        tick_every_reason(app)
        app.click("Approve")
        said.append(app.sees("MessageOnInvoice"))

    assert said == [
        "Your approval is saved.",
        "The invoice is approved.",
    ]
    assert state_of(admin, invoice_id) == "approved"


class InTheApp:
    def __init__(self, app: PowerApp, number: str) -> None:
        self.app = app
        self.number = number

    def open(self) -> None:
        if self.app.screen == "InvoiceScreen":
            self.app.click("ToWaiting")
        open_invoice(self.app, self.number)
        tick_every_reason(self.app)

    def approve(self) -> str:
        self.app.click("Approve")
        return outcome_in(self.app.sees("MessageOnInvoice"))

    def unknown_texts(self) -> set[str]:
        return set(re.findall("“(.*?)”", self.app.sees("UnknownTexts") or ""))

    def is_told_to_finish(self) -> bool:
        return TO_FINISH in self.app.sees("DecideHelp")


@pytest.mark.parametrize("row", ROWS_IN_THE_APP)
def test_an_approval_in_the_app_covers_only_what_its_form_showed(
    open_app: OpenApp,
    admin: psycopg.Connection,
    row: str,
) -> None:
    name = f"App-row-{ROWS_IN_THE_APP.index(row)}"
    invoice_id = large_invoice(name)
    people = {who: InTheApp(open_app(who), name) for who in ("omar", "vera")}

    follow(ROWS[row], name, invoice_id, people, admin)


def test_an_invoice_that_can_only_be_rejected_says_so(open_app: OpenApp) -> None:
    load("App-4", responsible=OMAR)
    waiting("App-4", "A-4", document_faults=(DocumentFault.CREDIT_NOTE,))
    app = open_app("omar")
    open_invoice(app, "A-4")

    assert "This invoice can only be rejected." in app.sees("DecideHelp")
    assert app.sees("Approve") is None
    assert app.can_use("RejectReason")


def test_a_decision_about_an_older_version_is_refused_and_the_new_one_shown(
    open_app: OpenApp,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("App-5", responsible=OMAR)
    invoice_id = waiting("App-5", "A-5")
    approving, rejecting, correcting = (open_app("omar") for _ in range(3))
    for app in (approving, rejecting, correcting):
        open_invoice(app, "A-5")
    tick_every_reason(approving)
    rejecting.write("RejectReason", "Never ordered")
    correcting.click("Correct")
    correcting.write("ValueInput", "B-5", row=2)
    correct(omar, invoice_id, invoice_number="C-5")

    approving.click("Approve")
    rejecting.click("Reject")
    correcting.click("SaveCorrection")

    for app, message in (
        (approving, "MessageOnInvoice"),
        (rejecting, "MessageOnInvoice"),
        (correcting, "MessageOnCorrection"),
    ):
        assert "Nothing was saved. The core service did not accept" in app.sees(message)
    assert approving.sees("InvoiceTitle") == "Invoice C-5"
    assert correcting.sees("ValueInput", 2, "Default") == "B-5"
    assert state_of(admin, invoice_id) == "waiting_for_person"

    correcting.click("LeaveCorrection")
    assert correcting.sees("InvoiceTitle") == "Invoice C-5"


def with_pages(delivery: TestClient, name: str, number: str) -> UUID:
    load(name, responsible=OMAR)
    invoice_id = hand_in(delivery, two_pages(name))
    read = values(name, number, quantity=6).model_copy(update={"document_faults": None})
    with transaction("test caller") as connection:
        save_values(connection, invoice_id, read)
        save_sources(connection, invoice_id, sure_sources(read))
    match_alone(invoice_id)
    return invoice_id


@pytest.mark.parametrize("late", ["invoice", "first page", "second page", "approval"])
def test_a_late_answer_changes_nothing_on_the_screen_of_another_invoice(
    open_app: OpenApp,
    omar: TestClient,
    delivery: TestClient,
    late: str,
) -> None:
    name = f"Late {late}"
    first = with_pages(delivery, f"{name} one", f"{name} 1")
    second = with_pages(delivery, f"{name} two", f"{name} 2")
    app = open_app("omar")
    match late:
        case "invoice":
            app.hold(f"/invoices/{first}")
            open_invoice(app, f"{name} 1")
        case "first page":
            app.hold(f"/invoices/{first}/pages/1")
            open_invoice(app, f"{name} 1")
        case "second page":
            open_invoice(app, f"{name} 1")
            app.hold(f"/invoices/{first}/pages/2")
            app.click("PageButtonInvoice", 2)
        case _:
            open_invoice(app, f"{name} 1")
            tick_every_reason(app)
            app.hold("/approvals")
            app.click("Approve")
    app.click("ToWaiting")
    open_invoice(app, f"{name} 2")

    app.late_answer_arrives()

    page_of_second = omar.get(f"/invoices/{second}/pages/1").json()["image"]
    assert app.screen == "InvoiceScreen"
    assert app.sees("InvoiceTitle") == f"Invoice {name} 2"
    assert app.sees("PageImageInvoice", what="Image") == page_of_second
    assert app.sees("MessageOnInvoice") == (
        f"Invoice {name} 1: The invoice is approved." if late == "approval" else ""
    )
    tick_every_reason(app)
    app.click("Approve")
    states = [omar.get(f"/invoices/{each}").json()["state"] for each in (first, second)]
    assert states == [
        "approved" if late == "approval" else "waiting_for_person",
        "approved",
    ]


def usable_on_the_form(app: PowerApp) -> set[str]:
    return {name for name in FORM if app.can_use(name)}


@pytest.mark.parametrize("answer", ["saved", "refused"])
def test_a_form_is_locked_until_its_save_is_answered(
    open_app: OpenApp,
    omar: TestClient,
    answer: str,
) -> None:
    name = f"App-15 {answer}"
    load(name, responsible=OMAR)
    invoice_id = waiting(name, name)
    app = open_app("omar")
    open_invoice(app, name)
    app.click("Correct")
    assert usable_on_the_form(app) == FORM
    app.write("ValueInput", "B-15", row=2)
    if answer == "refused":
        correct(omar, invoice_id, invoice_number="C-15")
    app.hold("/corrections")
    app.click("SaveCorrection")

    assert app.screen == "CorrectionScreen"
    assert usable_on_the_form(app) == set()
    with pytest.raises(ValueError, match="cannot use SaveCorrection"):
        app.click("SaveCorrection")

    app.late_answer_arrives()

    if answer == "saved":
        assert app.screen == "InvoiceScreen"
        assert app.sees("InvoiceTitle") == "Invoice B-15"
        assert app.sees("MessageOnInvoice") == "Your correction is saved."
        app.click("Correct")
    else:
        assert app.screen == "CorrectionScreen"
        assert app.sees("MessageOnCorrection").startswith("Nothing was saved.")
    assert usable_on_the_form(app) == FORM
    assert app.sees("ValueInput", 2, "Default") == "B-15"


@pytest.mark.parametrize("shown", ["the list", "another invoice"])
@pytest.mark.parametrize("answer", ["saved", "refused"])
def test_a_save_that_was_left_with_the_back_gesture_opens_and_closes_nothing(
    open_app: OpenApp,
    omar: TestClient,
    answer: str,
    shown: str,
) -> None:
    first, second = (f"App-{number} {answer} {shown}" for number in (16, 17))
    load(first, responsible=OMAR)
    load(second, responsible=OMAR)
    invoice_id = waiting(first, first)
    waiting(second, second)
    app = open_app("omar")
    app.back_enabled = True
    open_invoice(app, first)
    app.click("Correct")
    app.write("ValueInput", "B-16", row=2)
    if answer == "refused":
        correct(omar, invoice_id, invoice_number="C-16")
    app.hold("/corrections")
    app.click("SaveCorrection")

    app.go_back()
    assert app.screen == "InvoiceScreen"
    assert not app.can_use("Correct")
    app.go_back()
    if shown == "another invoice":
        open_invoice(app, second)
        assert not app.can_use("Correct")
    left = app.screen
    app.late_answer_arrives()

    assert app.screen == left
    message = "MessageOnList" if shown == "the list" else "MessageOnInvoice"
    assert app.sees(message).startswith(
        f"Invoice {first}: Your correction is saved."
        if answer == "saved"
        else f"Invoice {first}: Nothing was saved.",
    )
    if shown == "the list":
        open_invoice(app, second)
    assert app.sees("InvoiceTitle") == f"Invoice {second}"
    app.click("Correct")
    assert app.sees("ValueInput", 2, "Default") == second
    assert app.sees("MessageOnCorrection") == ""


def test_a_form_that_was_left_cannot_be_saved_beside_another_invoice(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-21", responsible=OMAR)
    load("App-22", responsible=OMAR)
    invoice_id = waiting("App-21", "A-21")
    waiting("App-22", "A-22")
    app = open_app("omar")
    open_invoice(app, "A-21")
    app.click("Correct")
    app.click("LeaveCorrection")
    app.click("ToWaiting")
    open_invoice(app, "A-22")
    with pytest.raises(ValueError, match="leaves the app"):
        app.go_back()

    app.back_enabled = True
    for _ in range(3):
        app.go_back()

    assert app.screen == "CorrectionScreen"
    assert usable_on_the_form(app) == {"LeaveCorrection"}
    kept = omar.get(f"/invoices/{invoice_id}").json()["values"]
    assert (kept["invoice_number"], kept["total"]) == ("A-21", "27.00")
    app.click("LeaveCorrection")
    app.click("Correct")
    assert app.sees("ValueInput", 2, "Default") == "A-22"
    assert usable_on_the_form(app) == FORM


def test_a_late_save_keeps_the_message_of_a_newer_approval(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-23", responsible=OMAR)
    invoice_id = waiting("App-23", "A-23")
    app = open_app("omar")
    app.back_enabled = True
    open_invoice(app, "A-23")
    app.click("Correct")
    app.write("ValueInput", "2026-03-14", row=4)
    app.hold("/corrections")
    app.click("SaveCorrection")
    app.go_back()
    tick_every_reason(app)
    app.click("Approve")
    app.late_answer_arrives()

    assert omar.get(f"/invoices/{invoice_id}").json()["state"] == "approved"
    assert app.sees("InvoiceState") == "Approved"
    assert app.sees("MessageOnInvoice") == (
        "The invoice is approved. Invoice A-23: Your correction is saved."
    )


def test_a_form_with_older_values_is_refused(
    open_app: OpenApp,
    omar: TestClient,
) -> None:
    load("App-13", responsible=OMAR)
    invoice_id = waiting("App-13", "A-13")
    app = open_app("omar")
    open_invoice(app, "A-13")
    app.click("Correct")
    app.write("ValueInput", "B-13", row=2)
    app.hold(f"/invoices/{invoice_id}")
    app.click("SaveCorrection")

    app.click("Correct")
    app.late_answer_arrives()
    app.write("ValueInput", "99.00", row=7)
    app.click("SaveCorrection")

    assert "Nothing was saved." in app.sees("MessageOnCorrection")
    kept = omar.get(f"/invoices/{invoice_id}").json()["values"]
    assert (kept["invoice_number"], kept["total"]) == ("B-13", "27.00")


def test_a_message_keeps_the_spaces_of_an_invoice_number(open_app: OpenApp) -> None:
    load("App-18", responsible=OMAR)
    waiting("App-18", "A  18")
    app = open_app("omar")
    open_invoice(app, "A  18")
    tick_every_reason(app)
    app.hold("/approvals")
    app.click("Approve")
    app.click("ToWaiting")
    app.late_answer_arrives()

    assert app.sees("MessageOnList") == "Invoice A  18: The invoice is approved."


def test_a_page_that_failed_says_nothing_about_the_next_invoice(
    open_app: OpenApp,
    delivery: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_pages(delivery, "App-19", "A-19")
    second = with_pages(delivery, "App-20", "A-20")
    app = open_app("omar")
    open_invoice(app, "A-19")
    with monkeypatch.context() as stopped:
        stopped.setenv("PGPORT", "9")
        app.click("PageButtonInvoice", 2)
    assert "does not answer" in app.sees("NoPageTextInvoice")

    app.click("ToWaiting")
    app.hold(f"/invoices/{second}/pages/1")
    open_invoice(app, "A-20")

    assert app.sees("InvoiceTitle") == "Invoice A-20"
    assert app.sees("NoPageTextInvoice") is None


def test_spaces_inside_a_value_stay(open_app: OpenApp, omar: TestClient) -> None:
    load("App-14", responsible=OMAR)
    invoice_id = waiting("App-14", "A  14")
    app = open_app("omar")
    open_invoice(app, "A  14")
    app.click("Correct")
    app.write("ValueInput", " 1.00 ", row=6)
    app.click("SaveCorrection")
    app.write("RejectReason", " Not  ours ")
    app.click("Reject")

    after = omar.get(f"/invoices/{invoice_id}").json()
    assert after["values"]["invoice_number"] == "A  14"
    assert after["values"]["tax"] == "1.00"
    assert after["rejected_because"] == "Not  ours"


def test_an_invoice_of_somebody_else_is_not_listed_and_cannot_be_opened(
    open_app: OpenApp,
    admin: psycopg.Connection,
) -> None:
    load("App-6", responsible=OMAR)
    invoice_id = waiting("App-6", "A-6")
    app = open_app("omar")
    listed = app.rows("WaitingList")
    give_to(admin, invoice_id, VERA)

    app.click("OpenInvoice", listed)

    assert app.screen == "WaitingScreen"
    assert app.sees("MessageOnList") == (
        "The invoice does not exist, or somebody else is responsible for it."
    )
    assert app.rows("WaitingList") == listed - 1


def test_a_correction_that_moves_the_invoice_away_ends_on_the_list(
    open_app: OpenApp,
    vera: TestClient,
) -> None:
    load("App-7", responsible=OMAR)
    load("App-8", responsible=VERA)
    invoice_id = waiting("App-7", "A-7")
    app = open_app("omar")
    open_invoice(app, "A-7")

    app.click("Correct")
    app.write("ValueInput", "PO-App-8", row=3)
    app.click("SaveCorrection")

    assert app.screen == "WaitingScreen"
    assert app.sees("MessageOnList") == (
        "Your correction is saved."
        " The invoice does not exist, or somebody else is responsible for it."
    )
    corrected = vera.get(f"/invoices/{invoice_id}").json()
    assert corrected["values"]["order_number"] == "PO-App-8"


def test_a_sign_in_that_has_ended_shows_no_invoice(port: int) -> None:
    with run(f"http://127.0.0.1:{port}", "not-a-token") as program:
        app = PowerApp(program)

        assert app.sees("ListProblemText") == "Your sign-in has ended. Sign in again."
        assert app.rows("WaitingList") == 0


def test_a_core_that_does_not_answer_never_looks_like_a_saved_decision(
    open_app: OpenApp,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load("App-9", responsible=OMAR)
    waiting("App-9", "A-9")
    app = open_app("omar")
    open_invoice(app, "A-9")
    tick_every_reason(app)

    monkeypatch.setenv("PGPORT", "9")
    app.click("Approve")

    assert app.screen == "WaitingScreen"
    assert "The decision may have been saved." in app.sees("MessageOnList")
    assert app.sees("ListProblemText") == (
        "The core service does not answer. Try again in a moment."
    )

    with run("http://127.0.0.1:9", "not-a-token") as program:
        assert "does not answer" in PowerApp(program).sees("ListProblemText")


def test_the_message_ends_with_the_reason_of_the_core(
    port: int,
    omar: TestClient,
) -> None:
    load("App-10", responsible=OMAR)
    invoice_id = waiting("App-10", "A-10")
    refusal = omar.post(
        f"/invoices/{invoice_id}/rejections",
        json={"invoice_version": 1, "reason": "Never ordered"},
    )
    with run(f"http://127.0.0.1:{port}", "not-a-token") as program:
        PowerApp(program)
        body = json.dumps(refusal.text).replace('\\"', '""')
        program.host_calls('Set(Problem, "Nothing was saved.")')
        program.host_calls(f"Set(CoreAnswer, {body})")
        message = program.value("Message")

    assert message == f"Nothing was saved. {refusal.json()['detail']}"

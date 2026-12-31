import re
from dataclasses import replace
from html import unescape
from typing import Any
lazy from collections.abc import Callable, Iterator
lazy from pathlib import Path
lazy from uuid import UUID

import pytest
from fastapi.testclient import TestClient
lazy import psycopg

from integration.test_approval import OTHER_ACCOUNT, costly, waiting
from integration.test_approval_table import (
    ROWS,
    TO_FINISH,
    follow,
    large_invoice,
    outcome_in,
)
from integration.test_matching import ACCOUNT, load, state_of
from integration.test_processing import SUPPLIER, PerfectReader, arrive, drawn, opened
from invoice_approval.approval_page.core import Core, client_of
from invoice_approval.approval_page.web import create_page
from invoice_approval.processing.step import save
from invoice_approval.processing.turns import Turn
from invoice_approval.reading.document_check import check_document
from invoice_approval.reading.reader import Companies, Missing, WhyMissing
from invoice_approval.rules import DocumentFault
from tests import callers
from tests.test_approval_page import PAGE, field, form_of, text_of

type Json = dict[str, Any]
type Browser = Callable[[str], TestClient]


@pytest.fixture
def browser(port: int, tmp_path: Path) -> Iterator[Browser]:
    core = Core(client_of(port))
    app = create_page(core, lambda user: callers.local_token(user, tmp_path), 8010)
    with TestClient(app, base_url=PAGE) as whole_run:

        def sign_in(user: str) -> TestClient:
            person = TestClient(app, base_url=PAGE, headers={"Origin": PAGE})
            person.portal = whole_run.portal
            answer = person.post("/sign-in", data={"user": user})
            assert answer.status_code == 200
            return person

        yield sign_in


def decide(person: TestClient, invoice_id: UUID, action: str, **fields: object) -> str:
    path = f"/invoices/{invoice_id}"
    sent = form_of(person.get(path).text, f"{path}/{action}") | fields
    return text_of(person.post(f"{path}/{action}", data=sent).text)


class InThePage:
    def __init__(self, browser: TestClient, invoice_id: UUID) -> None:
        self.browser = browser
        self.path = f"/invoices/{invoice_id}"
        self.page = ""
        self.form: Json = {}

    def open(self) -> None:
        self.page = self.browser.get(self.path).text
        reasons = re.findall(r'name="accept" value="(\w+)"', self.page)
        self.form = form_of(self.page, f"{self.path}/approve") | {"accept": reasons}

    def approve(self) -> str:
        self.page = self.browser.post(f"{self.path}/approve", data=self.form).text
        return outcome_in(text_of(self.page))

    def unknown_texts(self) -> set[str]:
        shown = re.findall(r'<ul class="unknown">.*?</ul>', self.page, re.DOTALL)
        return set(re.findall("<li>(.*?)</li>", "".join(shown)))

    def is_told_to_finish(self) -> bool:
        return TO_FINISH in text_of(self.page)


@pytest.mark.parametrize("row", ROWS)
def test_an_approval_in_the_page_covers_only_what_its_form_showed(
    browser: Browser,
    admin: psycopg.Connection,
    row: str,
) -> None:
    name = f"Page-{list(ROWS).index(row)}"
    invoice_id = large_invoice(name)
    people = {who: InThePage(browser(who), invoice_id) for who in ("omar", "vera")}

    follow(ROWS[row], name, invoice_id, people, admin)


def test_two_people_correct_approve_and_reject_in_the_page(
    browser: Browser,
    admin: psycopg.Connection,
) -> None:
    vera, omar = browser("vera"), browser("omar")
    load("Medlar", responsible=callers.OMAR)
    corrected = waiting("Medlar", "ME-1", total=None)
    rejected = waiting("Medlar", "<script>ME-2</script>")
    _, large = costly("Tamarisk", 10_000)
    load("Hawthorn", responsible=callers.VERA)
    of_vera = waiting("Hawthorn", "HA-1")
    path = f"/invoices/{corrected}/correct"
    form = form_of(omar.get(path).text, path)

    listed = omar.get("/").text
    after_correction = text_of(
        omar.post(
            path,
            data=form
            | {
                "supplier": "Medlar Ltd",
                "invoice_number": "ME-1",
                "order_number": "PO-Medlar",
                "date": "2026-03-14",
                "currency": "GBP",
                "tax": "0",
                "total": "27.00",
                "description": "Copy paper A4",
                "quantity": "6",
                "unit_price": "4.50",
                "amount": "27.00",
                "do": "save",
            },
        ).text,
    )
    approved = decide(omar, corrected, "approve", accept="document_not_checked")
    turned_down = decide(vera, rejected, "reject", reason="Never ordered")
    reasons = ["total_too_large", "document_not_checked"]
    stale = form_of(omar.get(f"/invoices/{large}").text, f"/invoices/{large}/reject")
    without_a_tick = decide(vera, large, "approve")
    once = decide(vera, large, "approve", accept=reasons)
    still = state_of(admin, large)
    twice = decide(omar, large, "approve", accept=reasons)
    too_late = omar.post(
        f"/invoices/{large}/reject",
        data=stale | {"reason": "Too late"},
    )

    assert f'href="/invoices/{corrected}"' in listed
    assert f'href="/invoices/{of_vera}"' not in listed
    assert "<script>ME-2" in unescape(listed)
    assert "<script>ME-2" not in listed
    assert omar.get(f"/invoices/{of_vera}").status_code == 404
    assert "Waits for a person" in after_correction
    assert "Total 27.00 Corrected by omar" in after_correction
    assert "The invoice is approved." in approved
    assert "Total: nothing became 27.00." in approved
    assert "Rejected, because: Never ordered" in turned_down
    assert "Nothing was saved. Name exactly these reasons" in without_a_tick
    assert "Approved so far by vera." in once
    assert still == "waiting_for_person"
    assert "The invoice is approved." in twice
    assert too_late.status_code == 409
    assert [state_of(admin, each) for each in (corrected, rejected, large)] == [
        "approved",
        "rejected",
        "approved",
    ]


@pytest.mark.parametrize(
    ("name", "in_the_file"),
    [
        ("Betony", {"document_faults": (DocumentFault.CREDIT_NOTE,)}),
        ("Tansy", {"bank_accounts": (ACCOUNT, OTHER_ACCOUNT)}),
    ],
)
def test_an_invoice_that_can_never_be_approved_can_only_be_rejected(
    browser: Browser,
    name: str,
    in_the_file: Json,
) -> None:
    load(name, responsible=callers.OMAR)
    invoice_id = waiting(name, f"{name}-1", **in_the_file)

    page = text_of(browser("omar").get(f"/invoices/{invoice_id}").text)

    assert "This invoice can only be rejected." in page
    assert "First correct the values" not in page


def test_a_correction_that_moves_the_invoice_away_ends_on_the_list(
    browser: Browser,
) -> None:
    omar = browser("omar")
    load("Comfrey", responsible=callers.OMAR)
    load("Fennel", responsible=None)
    invoice_id = waiting("Comfrey", "CO-1")
    path = f"/invoices/{invoice_id}/correct"
    line = {"description": "Copy paper A4", "quantity": "6", "unit_price": "4.50"}
    typed = {"supplier": "Comfrey Ltd", "invoice_number": "CO-1", "currency": "GBP"}
    form = form_of(omar.get(path).text, path) | typed | line
    form |= {"date": "2026-03-14", "tax": "0", "total": "27.00", "amount": "27.00"}

    page = omar.post(path, data=form | {"order_number": "PO-Fennel", "do": "save"})

    assert page.status_code == 200
    assert page.url.path == "/"
    assert (
        "Your correction is saved. Somebody else is now responsible for it, or"
        " nobody is."
    ) in text_of(page.text)
    assert "There is no such invoice" not in page.text
    assert browser("vera").get(f"/invoices/{invoice_id}").status_code == 200


def test_the_page_shows_the_files_that_were_not_accepted_to_who_sees_all(
    browser: Browser,
) -> None:
    assert browser("vera").get("/not-accepted").status_code == 200
    refused = browser("omar").get("/not-accepted")

    assert refused.status_code == 403
    assert "You do not have the right to do this." in refused.text


def as_a_browser_sends(page: str) -> Json:
    inputs = re.findall(r'<input (?:id="\w+" )?name="(\w+)" value="([^"]*)"', page)
    sent: Json = {}
    for name, value in inputs:
        sent.setdefault(name, []).append(unescape(value))
    path = re.findall(r'action="(/invoices/[^"]+/correct)"', page)[0]
    return form_of(page, path) | sent


def test_a_person_takes_over_five_proposals_one_by_one_and_the_history_says_who(
    browser: Browser,
    delivery: TestClient,
    vera: TestClient,
) -> None:
    arrived = arrive(delivery, 61111, 61112)
    companies = Companies(("Halvermere",), (SUPPLIER.name,))
    outcomes: list[str] = []
    for (invoice_id, invoice), has_proposals in zip(
        arrived,
        (True, False),
        strict=True,
    ):
        pdf = drawn(invoice)
        proposed = {
            "supplier": invoice.supplier.name,
            "invoice_number": invoice.number,
            "order_number": invoice.order_number,
            "date": "Mon 16 Mar 2026",
            "currency": invoice.currency,
        }
        missing = {
            name: Missing(WhyMissing.NO_SOURCE, text if has_proposals else None)
            for name, text in proposed.items()
        }
        reading = replace(PerfectReader(invoice).read(pdf, companies), **missing)
        saved = save(Turn(invoice_id, 1), check_document(pdf), reading, other_texts=())
        outcomes.append(saved.about)
    [(invoice_id, invoice), _] = arrived
    person, path = browser("vera"), f"/invoices/{invoice_id}/correct"
    names = ("supplier", "invoice_number", "order_number", "date", "currency")

    before = opened(vera, invoice_id)
    page = person.get(path).text
    filled = [[field(page, name) for name in names]]
    for name in names:
        page = person.post(
            path,
            data=as_a_browser_sends(page) | {"do": f"use {name}"},
        ).text
        filled.append([field(page, each) for each in names])
    unsaved = opened(vera, invoice_id)
    done = text_of(
        person.post(path, data=as_a_browser_sends(page) | {"do": "save"}).text,
    )

    right = [SUPPLIER.name, invoice.number, invoice.order_number, "2026-03-16", "EUR"]
    by_vera = {"corrected_by": f"user {callers.VERA}"}
    reasons = [f"{name}_missing" for name in names]
    assert outcomes == [", ".join(["waiting_for_person", *reasons])] * 2
    assert before["sources"]["date"] == {
        "missing": "no_source",
        "proposed": "2026-03-16",
    }
    assert filled == [
        [*right[:count], *[""] * (len(right) - count)] for count in range(6)
    ]
    assert unsaved == before
    assert "The invoice now goes through and is approved." in done
    assert f"by vera Supplier: nothing became {SUPPLIER.name}." in done
    after = opened(vera, invoice_id)
    assert [after["sources"][name] for name in names] == [by_vera] * 5
    assert after["sources"]["total"] == before["sources"]["total"]

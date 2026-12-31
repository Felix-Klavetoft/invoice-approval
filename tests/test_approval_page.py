import json
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any
lazy from pathlib import Path

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from invoice_approval.approval_page import words
from invoice_approval.approval_page.__main__ import main
from invoice_approval.approval_page.answers import CELLS
from invoice_approval.approval_page.core import Core
from invoice_approval.approval_page.web import create_page
from invoice_approval.reading.reader import WhyMissing
from invoice_approval.rules import Reason
from tests.callers import ISSUER_KEY, OMAR, VERA, private_pem
from tests.foundry_stand_in import serve

type Json = dict[str, Any]

PAGE = "http://127.0.0.1:8010"
ID = "01a2ba94-3c1e-7d0a-9b57-5a8f7c0e9d11"
INVOICE = f"/invoices/{ID}"
SCRIPT = "<script>alert(1)</script>"
PLACE: Json = {"page": 1, "left": 70, "bottom": 700, "right": 170, "top": 712}
FOUND: Json = {"places": [PLACE]}
IMAGE = "data:image/png;base64,iVBORw0KGgo="


def token_of(user: str) -> str:
    return f"secret-token-of-{user}"


def a_line(number: int) -> Json:
    return {
        "description": f"Shelf {number}",
        "quantity": "2",
        "unit_price": "3.40",
        "amount": "6.80",
    }


def an_invoice(**changes: object) -> Json:
    cells: Json = dict.fromkeys(CELLS, FOUND)
    invoice: Json = {
        "id": ID,
        "version": 3,
        "state": "waiting_for_person",
        "responsible": str(OMAR),
        "rejected_because": None,
        "values": {
            "supplier": "Birch Paper Ltd",
            "invoice_number": "BP-17",
            "order_number": None,
            "date": "2026-03-14",
            "currency": "GBP",
            "lines": [a_line(1), a_line(2), a_line(3)],
            "tax": "0",
            "total": "12500.00",
            "bank_accounts": ["GB00TEST0002"],
        },
        "sources": {
            "supplier": FOUND,
            "invoice_number": {"corrected_by": f"user {VERA}"},
            "order_number": {"missing": "no_source"},
            "date": FOUND,
            "currency": FOUND,
            "lines": [cells, cells, cells],
            "tax": FOUND,
            "total": {"places": [PLACE | {"page": 2}]},
        },
        "review": {
            "unknown_texts": [],
            "texts_fingerprint": "of no text",
            "reasons": ["total_too_large"],
            "acceptable_reasons": ["total_too_large"],
            "can_only_be_rejected": False,
            "rules_version": 2,
            "purchase_order": {
                "version": 4,
                "order_number": "PO-1",
                "currency": "GBP",
                "responsible": str(OMAR),
                "lines": [
                    {
                        "line_number": 1,
                        "description": "Shelf 1",
                        "quantity": "10",
                        "unit_price": "3.40",
                    },
                ],
            },
            "left_on_order": [{"line_number": 1, "quantity_left": "7"}],
            "supplier": {
                "version": 5,
                "name": "Birch Paper Ltd",
                "bank_account": "GB00 TEST 0001",
            },
            "people_needed": 1,
            "approved_by": [],
        },
        "history": [],
    }
    return invoice | changes


def a_page(**changes: object) -> Json:
    return {
        "number": 1,
        "page_count": 2,
        "image": IMAGE,
        "left": 10,
        "bottom": 20,
        "width": 595,
        "height": 842,
        "rotation": 0,
    } | changes


class FakeCore:
    def __init__(self) -> None:
        self.mode = "local"
        self.answers: dict[str, tuple[int, object]] = {
            "/invoices/waiting": (200, []),
            INVOICE: (200, an_invoice()),
            f"{INVOICE}/pages/1": (200, a_page()),
            f"{INVOICE}/pages/2": (200, a_page(number=2)),
        }
        self.tokens: set[str | None] = set()
        self.posted: defaultdict[str, list[Json]] = defaultdict(list)

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/healthz":
            return httpx2.Response(200, json={"status": "ok", "mode": self.mode})
        self.tokens.add(request.headers.get("Authorization"))
        if request.method == "POST":
            self.posted[request.url.path].append(json.loads(request.content))
        status, body = self.answers[request.url.path]
        if isinstance(body, Exception):
            raise body
        if isinstance(body, bytes):
            return httpx2.Response(status, content=body)
        return httpx2.Response(status, json=body)


@pytest.fixture
def core() -> FakeCore:
    return FakeCore()


@pytest.fixture
def browser(core: FakeCore) -> TestClient:
    client = httpx2.AsyncClient(
        base_url="http://core",
        transport=httpx2.MockTransport(core.answer),
    )
    app = create_page(Core(client), token_of, 8010)
    return TestClient(app, base_url=PAGE, headers={"Origin": PAGE})


@pytest.fixture
def vera(browser: TestClient) -> TestClient:
    assert browser.post("/sign-in", data={"user": "vera"}).status_code == 200
    return browser


def form_of(page: str, action: str) -> Json:
    [form] = re.findall(rf'<form[^>]* action="{action}".*?</form>', page, re.DOTALL)
    return {
        "form_token": form_token(page),
        **{
            name: unescape(value)
            for name, value in re.findall(
                r'<input type="hidden" name="(\w+)" value="([^"]*)"',
                form,
            )
        },
    }


def form_token(page: str) -> str:
    return re.findall(r'name="form_token" value="([^"]+)"', page)[0]


def text_of(page: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", page)).split())


def a_correction(browser: TestClient, **changes: object) -> Json:
    hidden = form_of(browser.get(f"{INVOICE}/correct").text, f"{INVOICE}/correct")
    lines = [a_line(1), a_line(2), a_line(3), dict.fromkeys(a_line(1), "")]
    return {
        **hidden,
        "supplier": "Birch Paper Ltd",
        "invoice_number": "BP-17",
        "order_number": " PO-1 ",
        "date": "2026-03-14",
        "currency": "GBP",
        "tax": "",
        "total": "13.60",
        **{name: [line[name] for line in lines] for name in lines[0]},
        "do": "save",
    } | changes


def test_a_date_is_written_without_a_zero_before_the_day() -> None:
    in_march = datetime(2026, 3, 5, 12, 0, tzinfo=UTC).astimezone()

    assert words.moment(in_march.replace(day=5, hour=12, minute=0)) == (
        "5 March 2026, 12:00"
    )


def test_the_list_says_in_words_what_waits_and_why(
    core: FakeCore,
    vera: TestClient,
) -> None:
    since = datetime.now(UTC) - timedelta(days=3, hours=1)
    waiting = {
        "id": ID,
        "supplier": SCRIPT,
        "invoice_number": "BP-17",
        "date": "2026-03-14",
        "currency": "GBP",
        "total": "1204.50",
        "waiting_since": since.isoformat(),
        "reasons": ["price_differs", "a_new_reason", "tax_missing", "date_missing"],
    }
    core.answers["/invoices/waiting"] = (200, [waiting])

    page = vera.get("/")

    assert SCRIPT not in page.text
    assert (
        f"BP-17 {SCRIPT} 1,204.50 GBP 2026-03-14 Has waited 3 days A price differs from"
        " the order. A new reason. The tax is missing. And 1 more reason."
    ) in text_of(page.text)
    assert f'href="{INVOICE}"' in page.text


def test_an_invoice_shows_each_value_with_its_source_order_and_account(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[INVOICE] = (
        200,
        an_invoice(
            history=[
                {
                    "changed_at": "2026-03-15T10:00:00Z",
                    "who": f"user {VERA}",
                    "table_name": "invoices",
                    "old_value": {"state": "read", "read_values": {"total": "9"}},
                    "new_value": {"state": "read", "read_values": {"total": "10"}},
                },
            ],
        ),
    )

    page = vera.get(INVOICE).text
    text = text_of(page)

    for shown in (
        "Supplier Birch Paper Ltd Page 1",
        "Invoice number BP-17 Corrected by vera",
        "Order number Missing Not found at its label on the page",
        "Total 12,500.00 Page 2",
        "Order PO-1 omar is responsible for it.",
        "1 Shelf 1 3.40 10 7",
        "On the invoice GB00 TEST 0002 Saved for Birch Paper Ltd GB00 TEST 0001",
        "by vera Total: 9 became 10.",
    ):
        assert shown in text
    assert '<rect x="58.0" y="148.0" width="104.0" height="16.0"/>' in page
    assert 'id="box-line-3-amount"' in page
    assert 'id="box-total"' not in page
    assert f'href="{INVOICE}?page=2#box-total"' in page
    assert 'id="box-total"' in vera.get(f"{INVOICE}?page=2").text


def test_a_turned_page_gets_no_box(core: FakeCore, vera: TestClient) -> None:
    core.answers[f"{INVOICE}/pages/1"] = (200, a_page(rotation=90))

    page = vera.get(INVOICE).text

    assert IMAGE in page
    assert "<rect" not in page


def test_a_file_that_cannot_be_drawn_says_why_and_is_downloaded(
    core: FakeCore,
    vera: TestClient,
) -> None:
    detail = "The page cannot be drawn. The PDF needs a password."
    core.answers[f"{INVOICE}/pages/1"] = (409, {"detail": detail})
    core.answers[f"{INVOICE}/file"] = (200, b"%PDF-1.7")

    page = vera.get(INVOICE)
    file = vera.get(f"{INVOICE}/file")

    assert detail in text_of(page.text)
    assert "Birch Paper Ltd" in page.text
    assert file.content == b"%PDF-1.7"
    assert file.headers["Content-Disposition"].startswith("attachment;")
    assert file.headers["X-Content-Type-Options"] == "nosniff"


def test_text_from_strangers_is_never_markup(core: FakeCore, vera: TestClient) -> None:
    sent = json.dumps(an_invoice()).replace("Birch Paper Ltd", SCRIPT)
    sent = sent.replace("Shelf ", '\\" autofocus onfocus=alert(1) ')
    core.answers[INVOICE] = (200, json.loads(sent))
    refused = {
        "id": ID,
        "sender": SCRIPT,
        "subject": SCRIPT,
        "received_at": "2026-03-15T10:00:00Z",
        "file_name": f"{SCRIPT}.pdf",
        "not_accepted_because": "The file is not a PDF.",
    }
    files = {"count": 1, "attachments": [refused]}
    core.answers["/attachments/not-accepted"] = (200, files)

    for path in (INVOICE, f"{INVOICE}/correct", "/not-accepted"):
        page = vera.get(path)

        assert page.status_code == 200
        assert SCRIPT in unescape(page.text)
        assert SCRIPT not in page.text
        assert '" autofocus' not in page.text
        assert "script-src 'self';" in page.headers["Content-Security-Policy"]
        assert "unsafe" not in page.headers["Content-Security-Policy"]


def test_a_correction_sends_the_whole_set_without_removed_and_empty_lines(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[f"{INVOICE}/corrections"] = (200, {"state": "waiting_for_person"})

    page = vera.post(f"{INVOICE}/correct", data=a_correction(vera, remove="2"))

    assert core.posted[f"{INVOICE}/corrections"] == [
        {
            "invoice_version": 3,
            "values": {
                "supplier": "Birch Paper Ltd",
                "invoice_number": "BP-17",
                "order_number": "PO-1",
                "date": "2026-03-14",
                "currency": "GBP",
                "lines": [a_line(1), a_line(3)],
                "tax": None,
                "total": "13.60",
            },
        },
    ]
    assert "Your correction is saved." in page.text
    assert "Your correction is saved." not in vera.get(INVOICE).text


def test_the_word_about_a_decision_is_shown_only_with_its_own_invoice(
    core: FakeCore,
    vera: TestClient,
) -> None:
    other = "/invoices/5f8c7b0e-3f4b-4c8e-9a53-0a4e0d9c1b77"
    core.answers[other] = (200, an_invoice(id=other.rpartition("/")[2]))
    core.answers[f"{other}/pages/1"] = (200, a_page())
    core.answers[f"{INVOICE}/rejections"] = (200, {"state": "rejected"})
    form = form_of(vera.get(INVOICE).text, f"{INVOICE}/reject")

    answer = vera.post(
        f"{INVOICE}/reject",
        data={**form, "reason": "Cancelled"},
        follow_redirects=False,
    )
    in_other_tabs = [vera.get(path).text for path in (other, "/")]

    assert not any("The invoice is rejected." in page for page in in_other_tabs)
    assert "The invoice is rejected." in vera.get(answer.headers["Location"]).text


def test_a_saved_decision_is_told_also_when_its_invoice_cannot_be_shown(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[f"{INVOICE}/rejections"] = (200, {"state": "rejected"})
    form = form_of(vera.get(INVOICE).text, f"{INVOICE}/reject")
    core.answers[INVOICE] = (200, httpx2.ConnectError("gone"))

    page = vera.post(f"{INVOICE}/reject", data={**form, "reason": "Cancelled"})

    assert page.status_code == 503
    assert "The invoice is rejected." in page.text


WHAT_TO_DO_WITH_A_TEXT = (
    "Find each text on the page before you decide. If it is only a right address or "
    "e-mail address, have it saved for the supplier or, for your own company, in the "
    "settings. Then later invoices can go through."
)


def test_each_text_that_is_not_known_is_shown_with_the_reason(
    core: FakeCore,
    vera: TestClient,
) -> None:
    invoice = an_invoice()
    invoice["review"]["unknown_texts"] = ["VOID", SCRIPT]
    invoice["review"]["reasons"] = ["unknown_text"]
    invoice["review"]["acceptable_reasons"] = ["unknown_text"]
    core.answers[INVOICE] = (200, invoice)

    page = vera.get(INVOICE).text

    [shown] = re.findall(r'<ul class="unknown">(.*?)</ul>', page, re.DOTALL)
    texts = re.findall("<li>(.*?)</li>", shown)
    assert [unescape(text) for text in texts] == ["VOID", SCRIPT]
    assert SCRIPT not in page
    assert page.count("The page has text that the program does not know.") == 2
    assert WHAT_TO_DO_WITH_A_TEXT in page

    core.answers[INVOICE] = (200, an_invoice())
    assert WHAT_TO_DO_WITH_A_TEXT not in vera.get(INVOICE).text


def test_the_page_says_that_the_texts_or_the_supplier_are_not_certain(
    core: FakeCore,
    vera: TestClient,
) -> None:
    reasons = ["texts_not_checked", "supplier_uncertain"]
    review = an_invoice()["review"] | {
        "reasons": reasons,
        "acceptable_reasons": reasons,
    }
    core.answers[INVOICE] = (200, an_invoice(review=review))

    page = vera.get(INVOICE).text

    assert page.count("The texts on the pages were not checked.") == 2
    assert page.count("Several saved suppliers have the name on the invoice.") == 2


def with_proposals(**proposed: str) -> Json:
    invoice = an_invoice()
    for name, text in proposed.items():
        invoice["values"][name] = None
        invoice["sources"][name] = {"missing": "no_source", "proposed": text}
    return invoice


def field(page: str, name: str) -> str:
    [value] = re.findall(rf'<input id="{name}" name="{name}" value="([^"]*)"', page)
    return unescape(value)


def test_what_the_model_proposed_is_shown_as_not_confirmed_and_fills_nothing(
    core: FakeCore,
    vera: TestClient,
) -> None:
    proposed = {"supplier": SCRIPT, "date": "03/04/2026", "currency": "€"}
    core.answers[INVOICE] = (200, with_proposals(order_number="PO-1", **proposed))

    shown, form = vera.get(INVOICE).text, vera.get(f"{INVOICE}/correct").text

    for page in (shown, form):
        assert SCRIPT not in page
        for text in ("PO-1", *proposed.values()):
            assert (
                f"The model read {text} . Not confirmed, so compare it with the page."
            ) in text_of(page)
    assert [field(form, name) for name in ("order_number", *proposed)] == [""] * 4
    assert re.findall(r'name="do" value="use (\w+)"', form) == [
        "supplier",
        "order_number",
    ]


@pytest.mark.parametrize("day", ["2026-02-29", "1999-12-31"])
def test_a_proposed_date_that_cannot_be_saved_has_no_button(
    core: FakeCore,
    vera: TestClient,
    day: str,
) -> None:
    core.answers[INVOICE] = (200, with_proposals(date=day))

    page = vera.get(f"{INVOICE}/correct").text

    assert f"The model read {day} ." in text_of(page)
    assert "use date" not in page


def test_a_proposal_that_is_used_fills_its_own_field_and_saves_nothing(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[INVOICE] = (
        200,
        with_proposals(order_number="PO-1", date="2026-01-30"),
    )
    typed = a_correction(vera, order_number="", date="", total="99.95")

    page = vera.post(f"{INVOICE}/correct", data=typed | {"do": "use date"}).text

    names = ("date", "order_number", "total")
    assert [field(page, name) for name in names] == ["2026-01-30", "", "99.95"]
    assert re.findall(r'name="do" value="use (\w+)"', page) == ["order_number"]
    assert not core.posted


def test_a_proposal_for_another_version_of_the_invoice_is_not_used(
    core: FakeCore,
    vera: TestClient,
) -> None:
    invoice = with_proposals(order_number="PO-1")
    core.answers[INVOICE] = (200, invoice)
    typed = a_correction(vera, order_number="", do="use order_number")
    core.answers[INVOICE] = (200, invoice | {"version": 4})

    page = vera.post(f"{INVOICE}/correct", data=typed)

    assert page.status_code == 409
    assert field(page.text, "order_number") == ""
    assert "The invoice has changed since you opened it." in page.text


def test_a_value_that_is_written_wrong_is_marked_where_it_stands(
    core: FakeCore,
    vera: TestClient,
) -> None:
    problems = [
        {"loc": ["body", "values", "lines", 1, "amount"], "msg": "no"},
        {"loc": ["body", "values", "currency"], "msg": "no"},
    ]
    core.answers[f"{INVOICE}/corrections"] = (422, {"detail": problems})
    amounts = ["6.80", "6.80", "six", ""]
    sent = a_correction(vera, remove="2", amount=amounts, currency="pounds")

    page = vera.post(f"{INVOICE}/correct", data=sent)

    assert page.status_code == 422
    assert re.findall(r'id="fault-([\w-]+)"', page.text) == [
        "currency",
        "line-3-amount",
    ]
    assert 'value="six"' in page.text
    assert 'value="2" aria-label="Remove line 2" checked' in page.text


def test_another_page_or_more_lines_keep_what_was_written(
    core: FakeCore,
    vera: TestClient,
) -> None:
    sent = a_correction(vera, total="99.95")

    other_page = vera.post(f"{INVOICE}/correct", data=sent | {"do": "page 2"}).text
    more_lines = vera.post(f"{INVOICE}/correct", data=sent | {"do": "add-lines"}).text

    assert 'value="99.95"' in other_page
    assert "Page 2 of 2" in other_page
    assert 'value="99.95"' in more_lines
    assert more_lines.count('name="description"') == 6
    assert not core.posted


def test_an_approval_names_the_versions_and_the_ticked_reasons(
    core: FakeCore,
    vera: TestClient,
) -> None:
    review = an_invoice()["review"] | {"people_needed": 2}
    core.answers[INVOICE] = (200, an_invoice(review=review))
    core.answers[f"{INVOICE}/approvals"] = (200, {"state": "waiting_for_person"})
    before = vera.get(INVOICE).text
    sent = form_of(before, f"{INVOICE}/approve") | {"accept": "total_too_large"}
    half = review | {"approved_by": [f"user {VERA}"]}
    core.answers[INVOICE] = (200, an_invoice(review=half))

    after = vera.post(f"{INVOICE}/approve", data=sent).text

    assert core.posted[f"{INVOICE}/approvals"] == [
        {
            "invoice_version": 3,
            "purchase_order_version": 4,
            "supplier_version": 5,
            "rules_version": 2,
            "accepted_reasons": ["total_too_large"],
            "texts_fingerprint": "of no text",
        },
    ]
    assert "2 different people have to approve. Nobody has" in text_of(before)
    assert "Another person has to approve it too." in after
    assert "Approved so far by vera." in text_of(after)
    assert f'action="{INVOICE}/approve"' not in after


def test_the_word_about_a_decision_does_not_say_that_a_rejected_invoice_waits(
    core: FakeCore,
    vera: TestClient,
) -> None:
    review = an_invoice()["review"] | {"people_needed": 2}
    waits = an_invoice(review=review)
    rejected = an_invoice(state="rejected", rejected_because="Cancelled", review=None)
    said: list[str] = []
    for decision, path in (("approvals", "approve"), ("corrections", "correct")):
        core.answers[INVOICE] = (200, waits)
        core.answers[f"{INVOICE}/{decision}"] = (200, {"state": "waiting_for_person"})
        if path == "correct":
            sent = a_correction(vera)
        else:
            sent = form_of(vera.get(INVOICE).text, f"{INVOICE}/approve")
        core.answers[INVOICE] = (200, rejected)
        said.append(text_of(vera.post(f"{INVOICE}/{path}", data=sent).text))

    [after_approval, after_correction] = said
    assert "Your approval is saved." in after_approval
    assert "Your correction is saved." in after_correction
    for page in said:
        assert "Rejected, because: Cancelled" in page
        assert "has to approve" not in page
        assert "still waits" not in page


def test_a_reason_that_nobody_can_accept_leaves_no_way_to_approve(
    core: FakeCore,
    vera: TestClient,
) -> None:
    reasons = ["total_too_large", "price_differs"]
    review = an_invoice()["review"] | {"reasons": reasons}
    core.answers[INVOICE] = (200, an_invoice(review=review))

    page = vera.get(INVOICE).text

    assert f'action="{INVOICE}/approve"' not in page
    assert "This has to be solved: A price differs from the order." in text_of(page)


@pytest.mark.parametrize(
    ("form", "decision", "fields"),
    [
        ("approve", "approvals", {"accept": "total_too_large"}),
        ("reject", "rejections", {"reason": "Never ordered"}),
    ],
)
def test_a_decision_that_the_core_refuses_is_shown_in_words(
    core: FakeCore,
    vera: TestClient,
    form: str,
    decision: str,
    fields: Json,
) -> None:
    detail = "Name exactly these reasons: total_too_large, tax_too_high."
    core.answers[f"{INVOICE}/{decision}"] = (409, {"detail": detail})
    sent = form_of(vera.get(INVOICE).text, f"{INVOICE}/{form}") | fields

    page = vera.post(f"{INVOICE}/{form}", data=sent)

    assert page.status_code == 409
    assert (
        "Nothing was saved. Name exactly these reasons: total too large, tax too high."
    ) in text_of(page.text)


@pytest.mark.parametrize("form", ["approve", "reject"])
def test_the_links_after_a_refused_decision_open_the_other_page(
    core: FakeCore,
    vera: TestClient,
    form: str,
) -> None:
    refused = (409, {"detail": "The invoice now has version 4. Open it again."})
    core.answers |= {
        f"{INVOICE}/approvals": refused,
        f"{INVOICE}/rejections": refused,
    }
    sent = form_of(vera.get(INVOICE).text, f"{INVOICE}/{form}") | {"reason": "No"}

    page = vera.post(f"{INVOICE}/{form}", data=sent)
    links = re.findall(r'href="([^"]*page=2[^"]*)"', page.text)
    opened = [vera.get(str(page.url.join(unescape(link)))) for link in links]

    assert page.status_code == 409
    assert links == [f"{INVOICE}?page=2", f"{INVOICE}?page=2#box-total"]
    assert ["Page 2 of 2" in each.text for each in opened] == [True, True]


def test_a_decision_without_an_answer_says_that_it_may_be_saved(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[f"{INVOICE}/rejections"] = (200, httpx2.ReadTimeout("slow"))
    sent = form_of(vera.get(INVOICE).text, f"{INVOICE}/reject") | {"reason": "No"}

    page = vera.post(f"{INVOICE}/reject", data=sent)

    assert page.status_code == 503
    assert "The decision may have been saved." in page.text


def test_a_request_from_another_site_does_nothing(
    core: FakeCore,
    vera: TestClient,
) -> None:
    core.answers[f"{INVOICE}/rejections"] = (200, {"state": "rejected"})
    sent = form_of(vera.get(INVOICE).text, f"{INVOICE}/reject") | {"reason": "No"}
    path = f"{INVOICE}/reject"

    def status(headers: Json, changes: Json | None = None) -> int:
        data = sent | (changes or {})
        return vera.post(path, data=data, headers=headers).status_code

    refused = [
        status({"Origin": "http://evil.example"}),
        status({"Origin": "null"}),
        status({"Origin": "http://127.0.0.1:8000"}),
        status({"Origin": ""}),
        status({}, {"form_token": "guessed"}),
        status({"Host": "evil.example:8010", "Origin": "http://evil.example:8010"}),
    ]
    from_another_address = vera.get("/", headers={"Host": "evil.example:8010"})

    assert refused == [403, 403, 403, 403, 403, 421]
    assert from_another_address.status_code == 421
    assert not core.posted
    assert status({}) == 200
    assert len(core.posted[f"{INVOICE}/rejections"]) == 1


def test_the_token_goes_to_the_core_and_nowhere_else(
    core: FakeCore,
    browser: TestClient,
) -> None:
    signed_in = browser.post(
        "/sign-in",
        data={"user": "omar"},
        follow_redirects=False,
    )
    pages = [browser.get("/"), browser.get(INVOICE), browser.get(f"{INVOICE}/correct")]

    assert core.tokens == {f"Bearer {token_of('omar')}"}
    cookie = signed_in.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    for answer in (signed_in, *pages):
        assert token_of("omar") not in answer.text + str(answer.headers)
        assert answer.headers["Cache-Control"] == "no-store"
    assert "Files not accepted" not in pages[0].text


def test_nobody_gets_in_after_the_sign_in_has_ended(
    core: FakeCore,
    vera: TestClient,
) -> None:
    page = vera.get("/").text
    core.answers["/invoices/waiting"] = (401, {"detail": "Send a valid token."})

    refused_by_the_core = vera.get("/")
    core.answers["/invoices/waiting"] = (200, [])
    afterwards = vera.get("/", follow_redirects=False)
    vera.post("/sign-in", data={"user": "vera"})
    vera.post("/sign-out", data={"form_token": form_token(vera.get("/").text)})
    signed_out = vera.get(INVOICE)

    assert "No invoice waits" in page
    assert refused_by_the_core.status_code == 401
    assert "Your sign-in has ended." in refused_by_the_core.text
    assert afterwards.headers["Location"] == "/sign-in"
    assert signed_out.status_code == 401


def test_nobody_signs_in_when_the_core_is_not_in_local_mode(
    core: FakeCore,
    browser: TestClient,
) -> None:
    core.mode = "live"

    page = browser.post("/sign-in", data={"user": "vera"})

    assert "not in local mode" in page.text
    assert not core.tokens
    assert not browser.cookies


def test_words_are_only_for_codes_that_the_core_has() -> None:
    assert words.REASONS.keys() <= set(Reason)
    assert words.WHY_MISSING.keys() <= {*WhyMissing, "not_usable"}


def test_the_program_starts_only_with_a_core_in_local_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[Json] = []

    def note_the_start(_app: FastAPI, **told: object) -> None:
        started.append(told)

    monkeypatch.setattr(uvicorn, "run", note_the_start)
    key = tmp_path / "private.pem"
    key.write_bytes(private_pem(ISSUER_KEY))
    core = FastAPI()
    core.state.mode = "live"
    core.add_api_route("/healthz", lambda: {"mode": core.state.mode})

    with serve(core) as url:
        arguments = ["--core-port", url.rpartition(":")[2], "--key", str(key)]
        with pytest.raises(SystemExit) as in_live_mode:
            main(arguments)
        core.state.mode = "local"
        main(arguments)
    with pytest.raises(SystemExit) as without_a_core:
        main(arguments)

    assert "is in live mode" in str(in_live_mode.value)
    assert "No core service answers" in str(without_a_core.value)
    assert [told["host"] for told in started] == ["127.0.0.1"]

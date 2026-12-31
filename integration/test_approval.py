from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
lazy from uuid import UUID

import httpx2
import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient
lazy from httpx2 import Response

from integration.logic_apps import until
from integration.test_invoices import arrive, move
from integration.test_matching import (
    ACCOUNT,
    PRICE,
    Setup,
    load,
    match_alone,
    match_while,
    order_of,
    read,
    state_of,
    used,
    values,
    work_while,
)
from invoice_approval import approval, core_service
from invoice_approval.approval import (
    Approval,
    Decided,
    approve_invoice,
    fingerprint,
    lock_invoice,
)
from invoice_approval.confidence import Confidence
from invoice_approval.database import transaction
from invoice_approval.records import (
    NotAcceptedError,
    Supplier,
    Viewer,
    load_purchase_order,
    load_supplier,
)
from invoice_approval.rules import RULES_VERSION, DocumentFault
from invoice_approval.sources import OnThePage
from status_questions.sample_invoices import sure_sources
from tests.callers import OMAR, VERA
lazy from invoice_approval.rules import Reason

type Json = dict[str, object]

OTHER_ACCOUNT = "GB00 TEST 0002"
SEES_ALL = Viewer(user_id=None, sees_all=True)
NOT_CHECKED = "document_not_checked"
FOUND_IN_THE_FILE = ("bank_accounts", "document_faults", "not_read", "other_texts")


def waiting(name: str, number: str, **changes: object) -> UUID:
    update = {"document_faults": None} | changes
    invoice_id = read(values(name, number, quantity=6).model_copy(update=update))
    match_alone(invoice_id)
    return invoice_id


def costly(name: str, total: int, **changes: object) -> tuple[Setup, UUID]:
    price = Decimal(total) / 10
    setup = load(name, responsible=OMAR)
    [line] = setup.order.lines
    dearer = line.model_copy(update={"unit_price": price})
    with transaction("test caller") as connection:
        order = order_of(name, name, responsible=OMAR, lines=(dearer,))
        load_purchase_order(connection, order)
    [billed] = values(name, "1").lines
    full = billed.model_copy(update={"unit_price": price, "amount": Decimal(total)})
    update = {"lines": (full,), "total": Decimal(total)} | changes
    return setup, waiting(name, "1", **update)


def supplier_with(name: str, account: str) -> Supplier:
    return Supplier(
        supplier_number=f"S-{name}",
        name=f"{name} Ltd",
        bank_account=account,
    )


def change_account(name: str, account: str, who: str = "test caller") -> None:
    with transaction(who) as connection:
        load_supplier(connection, supplier_with(name, account))


def costly_after_a_change(name: str) -> UUID:
    _, invoice_id = costly(name, 10_000, document_faults=())
    with transaction("test caller") as connection:
        load_purchase_order(connection, order_of(f"{name}-2", name))
    change_account(name, OTHER_ACCOUNT)
    change_account(name, ACCOUNT)
    return invoice_id


def match_next(name: str, number: str) -> tuple[Reason, ...]:
    invoice = values(name, number, quantity=2)
    update = {"order_number": f"PO-{name}-2"}
    return match_alone(read(invoice.model_copy(update=update))).reasons


def as_seen(person: TestClient, invoice_id: UUID) -> Json:
    opened = person.get(f"/invoices/{invoice_id}").json()
    seen = opened["review"]
    return {
        "invoice_version": opened["version"],
        "purchase_order_version": seen["purchase_order"]["version"],
        "supplier_version": seen["supplier"]["version"],
        "rules_version": seen["rules_version"],
        "accepted_reasons": seen["reasons"],
        "texts_fingerprint": seen["texts_fingerprint"],
    }


def approve(person: TestClient, invoice_id: UUID, seen: Json | None = None) -> Response:
    body = as_seen(person, invoice_id) if seen is None else seen
    return person.post(f"/invoices/{invoice_id}/approvals", json=body)


def correct(person: TestClient, invoice_id: UUID, **changes: object) -> Response:
    opened = person.get(f"/invoices/{invoice_id}").json()
    written = opened["values"] | changes
    for not_corrected in FOUND_IN_THE_FILE:
        written.pop(not_corrected)
    return person.post(
        f"/invoices/{invoice_id}/corrections",
        json={"invoice_version": opened["version"], "values": written},
    )


def reject(person: TestClient, invoice_id: UUID, reason: str) -> Response:
    version = person.get(f"/invoices/{invoice_id}").json()["version"]
    return person.post(
        f"/invoices/{invoice_id}/rejections",
        json={"invoice_version": version, "reason": reason},
    )


def test_a_person_sees_what_waits_with_its_reasons_order_and_file(
    vera: TestClient,
    omar: TestClient,
) -> None:
    supplier, order = load("Aspen", responsible=OMAR)
    match_alone(read(values("Aspen", "A-1", quantity=3)))
    invoice_id = waiting("Aspen", "A-2")
    load("Aspen-2")
    of_nobody = waiting("Aspen-2", "A-3")

    own, everything = (
        {invoice["id"]: invoice for invoice in person.get("/invoices/waiting").json()}
        for person in (omar, vera)
    )
    opened = omar.get(f"/invoices/{invoice_id}").json()
    file = omar.get(f"/invoices/{invoice_id}/file")

    assert {str(invoice_id), str(of_nobody)} <= everything.keys()
    assert str(of_nobody) not in own
    since = datetime.fromisoformat(own[str(invoice_id)].pop("waiting_since"))
    assert timedelta(0) <= datetime.now(UTC) - since < timedelta(minutes=5)
    assert own[str(invoice_id)] == {
        "id": str(invoice_id),
        "version": 3,
        "responsible": str(OMAR),
        "supplier": "Aspen Ltd",
        "invoice_number": "A-2",
        "order_number": "PO-Aspen",
        "date": "2026-03-14",
        "currency": "GBP",
        "total": "27.00",
        "reasons": [NOT_CHECKED],
    }
    assert opened["values"]["total"] == "27.00"
    assert opened["review"] == {
        "reasons": [NOT_CHECKED],
        "unknown_texts": [],
        "texts_fingerprint": fingerprint(()),
        "acceptable_reasons": [NOT_CHECKED],
        "can_only_be_rejected": False,
        "rules_version": RULES_VERSION,
        "purchase_order": order.model_dump(mode="json"),
        "left_on_order": [{"line_number": 1, "quantity_left": "7"}],
        "supplier": supplier.model_dump(mode="json"),
        "people_needed": 1,
        "approved_by": [],
    }
    assert file.content == b"PO-Aspen A-2"
    assert file.headers["Content-Type"] == "application/pdf"


def test_an_invoice_of_someone_else_is_like_one_that_does_not_exist(
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Birch", responsible=VERA)
    invoice_id = waiting("Birch", "B-1")
    opened = vera.get(f"/invoices/{invoice_id}").json()
    written = values("Birch", "B-1").model_dump(mode="json")
    for not_corrected in FOUND_IN_THE_FILE:
        del written[not_corrected]
    seen = {"invoice_version": opened["version"]}
    path = f"/invoices/{invoice_id}"

    answers = [
        omar.get(path),
        omar.get(f"{path}/file"),
        omar.post(f"{path}/corrections", json=seen | {"values": written}),
        omar.post(f"{path}/approvals", json=as_seen(vera, invoice_id)),
        omar.post(f"{path}/rejections", json=seen | {"reason": "No"}),
    ]

    assert {answer.status_code for answer in answers} == {404}
    assert state_of(admin, invoice_id) == "waiting_for_person"


def test_a_corrected_invoice_is_matched_again_and_can_go_through(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    _, order = load("Cherry", responsible=OMAR)
    invoice_id = waiting("Cherry", "C-1", document_faults=(), total=Decimal(28))
    opened = omar.get(f"/invoices/{invoice_id}").json()

    still_wrong = correct(omar, invoice_id, total="29.00").json()
    assert used(admin, order) == []
    right = correct(omar, invoice_id, total="27.00").json()

    after = omar.get(f"/invoices/{invoice_id}").json()
    assert opened["review"]["reasons"] == ["total_wrong"]
    assert still_wrong["state"] == "waiting_for_person"
    assert right == {
        "id": str(invoice_id),
        "version": after["version"],
        "state": "approved",
    }
    assert after["values"] == opened["values"] | {"total": "27.00"}
    assert after["review"] is None
    assert after["history"][-1]["who"] == f"user {OMAR}"
    assert used(admin, order) == [6]


def test_a_correction_cannot_change_what_was_found_in_the_file(
    omar: TestClient,
) -> None:
    load("Dogwood", responsible=OMAR)
    invoice_id = waiting("Dogwood", "D-1", bank_accounts=(OTHER_ACCOUNT,))
    path = f"/invoices/{invoice_id}"
    opened = omar.get(path).json()

    with_an_account = omar.post(
        f"{path}/corrections",
        json={"invoice_version": opened["version"], "values": opened["values"]},
    )
    without = correct(omar, invoice_id)

    after = omar.get(path).json()
    assert with_an_account.status_code == 422
    assert without.json()["state"] == "waiting_for_person"
    assert after["values"] == opened["values"]
    assert set(after["review"]["reasons"]) == {"bank_account_differs", NOT_CHECKED}


def test_an_invoice_without_values_can_be_filled_in(omar: TestClient) -> None:
    load("Fig", responsible=OMAR)
    with transaction("test caller") as connection:
        invoice_id = arrive(connection, b"not readable").invoice_id
        connection.execute(
            "UPDATE invoices SET responsible = %s WHERE id = %s",
            [OMAR, invoice_id],
        )
        move(connection, invoice_id, "waiting_for_person")
    written = values("Fig", "F-1").model_dump(mode="json")
    for not_corrected in FOUND_IN_THE_FILE:
        del written[not_corrected]
    version = omar.get(f"/invoices/{invoice_id}").json()["version"]

    corrected = omar.post(
        f"/invoices/{invoice_id}/corrections",
        json={"invoice_version": version, "values": written},
    )

    reasons = omar.get(f"/invoices/{invoice_id}").json()["review"]["reasons"]
    assert corrected.status_code == 200
    assert reasons == [NOT_CHECKED, "texts_not_checked", "bank_account_not_known"]
    assert approve(omar, invoice_id).json()["state"] == "approved"


@pytest.mark.parametrize(
    ("field", "saved"),
    [("date", date(1999, 12, 31)), ("invoice_number", "O\x92{}")],
)
def test_a_saved_value_outside_the_limits_of_a_correction_can_be_decided_about(
    omar: TestClient,
    field: str,
    saved: date | str,
) -> None:
    name = f"Olive {field}"
    load(name, responsible=OMAR)

    def waiting_with_it(number: str) -> UUID:
        value = saved.format(number) if isinstance(saved, str) else saved
        return waiting(name, number, **{field: value})

    first, second = waiting_with_it("1"), waiting_with_it("2")

    refused = correct(omar, first, tax="1")
    approved = approve(omar, first)
    corrected = correct(omar, second, **{field: None})
    rejected = reject(omar, second, "Never ordered")

    assert refused.status_code == 422
    assert [error["loc"] for error in refused.json()["detail"]] == [
        ["body", "values", field],
    ]
    assert approved.json()["state"] == "approved"
    assert corrected.status_code == 200
    assert rejected.json()["state"] == "rejected"


def test_an_invoice_opens_with_saved_records_that_have_a_control_character(
    omar: TestClient,
) -> None:
    supplier, order = load("Rowan", responsible=OMAR)
    invoice_id = waiting("Rowan", "1")
    with transaction("test caller") as connection:
        connection.execute(
            "UPDATE suppliers SET bank_account = %s WHERE id = %s",
            [f"{ACCOUNT}\x92", supplier.id],
        )
        connection.execute(
            "UPDATE purchase_order_lines SET description = %s"
            " WHERE purchase_order_id = %s",
            ["Paper\x92", order.id],
        )

    review = omar.get(f"/invoices/{invoice_id}").json()["review"]

    assert review["purchase_order"]["lines"][0]["description"] == "Paper\x92"
    assert review["supplier"]["bank_account"] == f"{ACCOUNT}\x92"


@pytest.mark.parametrize("is_corrected", [False, True])
def test_a_value_below_the_limit_waits_until_a_person_accepts_or_corrects_it(
    omar: TestClient,
    *,
    is_corrected: bool,
) -> None:
    name = f"Juniper-{is_corrected}"
    load(name, responsible=OMAR)
    invoice = values(name, "J-1")
    low = OnThePage(places=(), confidence=Confidence.LOW)
    sources = sure_sources(invoice).model_copy(update={"date": low})
    invoice_id = read(invoice, sources)
    match_alone(invoice_id)

    opened = omar.get(f"/invoices/{invoice_id}").json()
    answer = (
        correct(omar, invoice_id, date="2026-03-15")
        if is_corrected
        else approve(omar, invoice_id)
    )

    assert opened["review"]["reasons"] == ["date_unsure"]
    assert opened["sources"]["date"] == {"places": [], "confidence": "low"}
    assert opened["sources"]["total"] == {"places": [], "confidence": "high"}
    assert answer.json()["state"] == "approved"


def test_an_approval_names_exactly_the_reasons_that_hold(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    _, order = load("Gum", responsible=OMAR)
    invoice_id = waiting("Gum", "G-1", bank_accounts=None)
    seen = as_seen(omar, invoice_id)
    not_known = "bank_account_not_known"
    others: list[list[str]] = [
        [],
        [NOT_CHECKED],
        [NOT_CHECKED, not_known, "tax_too_high"],
    ]

    refused = [
        approve(omar, invoice_id, seen | {"accepted_reasons": reasons})
        for reasons in others
    ]
    assert used(admin, order) == []
    approved = approve(omar, invoice_id, seen)

    assert {answer.status_code for answer in refused} == {409}
    assert approved.json()["state"] == "approved"
    assert used(admin, order) == [6]
    [(who, accepted)] = admin.execute(
        "SELECT who, accepted_reasons FROM approvals WHERE invoice_id = %s",
        [invoice_id],
    )
    assert who == f"user {OMAR}"
    assert accepted == [NOT_CHECKED, not_known]


def test_a_reason_that_has_to_be_solved_cannot_be_accepted(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Holly", responsible=OMAR)
    invoice_id = waiting("Holly", "H-1", total=Decimal(28))

    answer = approve(omar, invoice_id)

    assert answer.status_code == 409
    assert "total_wrong" in answer.json()["detail"]
    assert state_of(admin, invoice_id) == "waiting_for_person"


@pytest.mark.parametrize(
    ("number", "status"),
    [
        ("---", 409),
        ("\N{AEGEAN NUMBER ONE}", 409),
        ("\N{GREEK CAPITAL LETTER PSI}", 200),
    ],
)
def test_a_number_that_leaves_nothing_to_compare_cannot_be_accepted(
    vera: TestClient,
    number: str,
    status: int,
) -> None:
    name = f"Hazel-{ord(number[0])}"
    load(name)
    invoice_id = waiting(name, number)

    seen = as_seen(vera, invoice_id)

    assert seen["accepted_reasons"] == [NOT_CHECKED, "invoice_number_unclear"]
    assert approve(vera, invoice_id, seen).status_code == status


@pytest.mark.parametrize("changed", ["invoice", "order", "supplier", "rules"])
def test_a_version_that_changed_after_it_was_seen_is_not_approved(
    vera: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    changed: str,
) -> None:
    name = f"Ivy-{changed}"
    load(name)
    invoice_id = waiting(name, "1", bank_accounts=None)
    seen = as_seen(vera, invoice_id)

    match changed:
        case "invoice":
            correct(vera, invoice_id, invoice_number="2")
        case "order":
            load(name, responsible=OMAR)
        case "supplier":
            renamed = supplier_with(name.upper(), ACCOUNT)
            same = renamed.model_copy(update={"supplier_number": f"S-{name}"})
            with transaction("test caller") as connection:
                load_supplier(connection, same)
        case _:
            monkeypatch.setattr(approval, "RULES_VERSION", RULES_VERSION + 1)

    assert approve(vera, invoice_id, seen).status_code == 409
    assert approve(vera, invoice_id).json()["state"] == "approved"


def test_a_changed_order_solves_a_reason(vera: TestClient) -> None:
    load("Juneberry")
    invoice_id = waiting("Juneberry", "J-1", currency="EUR")
    before = as_seen(vera, invoice_id)
    load("Juneberry", currency="EUR")
    after = as_seen(vera, invoice_id)

    assert before["accepted_reasons"] == [NOT_CHECKED, "currency_differs"]
    assert after["accepted_reasons"] == [NOT_CHECKED]
    assert approve(vera, invoice_id, after).json()["state"] == "approved"


def test_who_changed_the_bank_account_cannot_approve_or_correct_it_through(
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Katsura", responsible=OMAR)
    first = waiting("Katsura", "K-1", bank_accounts=(OTHER_ACCOUNT,))
    second = waiting(
        "Katsura",
        "K-2",
        bank_accounts=(OTHER_ACCOUNT,),
        document_faults=(),
        lines=values("Katsura", "K-2", quantity=4).lines,
        total=4 * PRICE,
    )
    change_account("Katsura", OTHER_ACCOUNT, who=f"user {VERA}")
    change_account("Katsura", OTHER_ACCOUNT.lower(), who="someone else")

    seen = as_seen(vera, first)
    by_vera = [approve(vera, first), approve(vera, second)]
    by_omar = approve(omar, first)
    by_vera.append(correct(vera, second))

    assert seen["accepted_reasons"] == [NOT_CHECKED, "bank_account_changed"]
    assert {answer.status_code for answer in by_vera} == {409}
    assert by_omar.json()["state"] == "approved"
    assert state_of(admin, second) == "waiting_for_person"
    assert correct(omar, second).json()["state"] == "approved"


def test_an_account_that_changes_during_the_matching_stops_the_invoice(
    admin: psycopg.Connection,
) -> None:
    load("Upas")
    match_alone(read(values("Upas", "U-1", quantity=2)))
    invoice = values("Upas", "U-2", quantity=2)
    invoice_id = read(invoice.model_copy(update={"bank_accounts": (OTHER_ACCOUNT,)}))
    changed = supplier_with("Upas", OTHER_ACCOUNT)

    matching = match_while(
        lambda held: load_supplier(held, changed),
        invoice_id,
        admin,
    )

    assert matching.reasons == ("bank_account_changed",)


def test_another_person_can_approve_an_invoice_after_a_changed_account(
    omar: TestClient,
) -> None:
    load("Viburnum", responsible=OMAR)
    change_account("Viburnum", OTHER_ACCOUNT, who=f"user {VERA}")
    change_account("Viburnum", ACCOUNT, who=f"user {VERA}")
    invoice_id = waiting("Viburnum", "V-1", document_faults=())

    assert as_seen(omar, invoice_id)["accepted_reasons"] == ["bank_account_changed"]
    assert approve(omar, invoice_id).json()["state"] == "approved"


def test_the_next_invoice_goes_through_when_people_have_approved_one(
    vera: TestClient,
    omar: TestClient,
) -> None:
    large = costly_after_a_change("Willow")

    approve(omar, large)
    after_one = match_next("Willow", "2")
    approve(vera, large)
    after_two = match_next("Willow", "3")
    change_account("Willow", OTHER_ACCOUNT)
    after_a_new_change = match_next("Willow", "4")

    assert after_one == ("bank_account_changed",)
    assert after_two == ()
    assert "bank_account_changed" in after_a_new_change


def test_an_invoice_that_moves_to_another_supplier_confirms_no_account(
    omar: TestClient,
) -> None:
    large = costly_after_a_change("Yew")
    load("Zelkova", responsible=OMAR)
    small = values("Zelkova", "1", quantity=2).model_dump(mode="json")

    first = approve(omar, large)
    moved = correct(omar, large, **small)
    review = omar.get(f"/invoices/{large}").json()["review"]
    approved = approve(omar, large)

    assert first.json()["state"] == "waiting_for_person"
    assert moved.json()["state"] == "waiting_for_person"
    assert review["unknown_texts"] == ["Yew Ltd"]
    assert approved.json()["state"] == "approved"
    assert match_next("Yew", "2") == ("bank_account_changed",)


def test_an_invoice_that_is_rejected_after_one_approval_confirms_no_account(
    omar: TestClient,
) -> None:
    large = costly_after_a_change("Yarrow")

    first = approve(omar, large)
    rejected = reject(omar, large, "Never delivered")

    assert first.json()["state"] == "waiting_for_person"
    assert rejected.json()["state"] == "rejected"
    assert match_next("Yarrow", "2") == ("bank_account_changed",)


def test_an_account_that_is_written_in_another_way_is_no_change(
    vera: TestClient,
) -> None:
    load("Mimosa", responsible=OMAR)
    change_account("Mimosa", ACCOUNT.lower().replace(" ", ""), who=f"user {VERA}")
    invoice_id = waiting("Mimosa", "M-1")

    seen = as_seen(vera, invoice_id)

    assert seen["accepted_reasons"] == [NOT_CHECKED]
    assert approve(vera, invoice_id).json()["state"] == "approved"


def test_the_first_load_of_a_supplier_is_no_change_of_its_account(
    vera: TestClient,
) -> None:
    change_account("Lime", ACCOUNT, who=f"user {VERA}")
    load("Lime")
    invoice_id = waiting("Lime", "L-1")

    assert approve(vera, invoice_id).json()["state"] == "approved"


def test_a_large_total_needs_two_different_people(
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    (_, order), invoice_id = costly("Mahogany", 10_000)

    first = approve(omar, invoice_id)
    again = approve(omar, invoice_id)
    seen = vera.get(f"/invoices/{invoice_id}").json()
    assert used(admin, order) == []
    second = approve(vera, invoice_id)
    history = vera.get(f"/invoices/{invoice_id}").json()["history"]
    approvals = [each for each in history if each["table_name"] == "approvals"]

    assert first.json()["state"] == "waiting_for_person"
    assert [each["who"] for each in approvals] == [f"user {OMAR}", f"user {VERA}"]
    assert again.status_code == 409
    assert seen["version"] == first.json()["version"]
    assert seen["review"]["people_needed"] == 2
    assert seen["review"]["approved_by"] == [f"user {OMAR}"]
    assert second.json()["state"] == "approved"
    assert used(admin, order) == [10]


@pytest.mark.parametrize("change", ["correction", "order"])
def test_a_change_voids_the_first_of_two_approvals(
    vera: TestClient,
    omar: TestClient,
    change: str,
) -> None:
    (_, order), invoice_id = costly(f"Nutmeg-{change}", 20_000)
    approve(omar, invoice_id)

    if change == "correction":
        correct(vera, invoice_id)
    else:
        [line] = order.lines
        dearer = line.model_copy(
            update={"unit_price": Decimal(2000), "quantity": Decimal(11)},
        )
        load(f"Nutmeg-{change}", responsible=OMAR, lines=(dearer,))

    assert approve(vera, invoice_id).json()["state"] == "waiting_for_person"
    assert approve(omar, invoice_id).json()["state"] == "approved"


def approve_as_seen(
    connection: psycopg.Connection,
    invoice_id: UUID,
    seen: Json,
) -> Decided | None:
    sent = Approval.model_validate(seen)
    return approve_invoice(connection, invoice_id, SEES_ALL, sent)


def test_two_approvals_at_once_approve_an_invoice_once(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    _, order = load("Olive")
    invoice_id = waiting("Olive", "O-1")
    seen = as_seen(vera, invoice_id)

    with pytest.raises(NotAcceptedError, match="It is approved"):
        work_while(
            lambda held: approve_as_seen(held, invoice_id, seen),
            lambda held: approve_as_seen(held, invoice_id, seen),
            admin,
        )

    assert state_of(admin, invoice_id) == "approved"
    assert used(admin, order) == [6]


def test_two_people_at_once_count_as_two(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    (_, order), invoice_id = costly("Pecan", 10_000)
    seen = as_seen(vera, invoice_id)

    second = work_while(
        lambda held: approve_as_seen(held, invoice_id, seen),
        lambda held: approve_as_seen(held, invoice_id, seen),
        admin,
    )

    assert second is not None
    assert second.state == "approved"
    assert used(admin, order) == [10]


def test_two_approvals_at_once_cannot_use_the_same_remainder(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    _, order = load("Quince")
    first, second = waiting("Quince", "Q-1"), waiting("Quince", "Q-2")
    seen = {each: as_seen(vera, each) for each in (first, second)}

    with pytest.raises(NotAcceptedError, match="not_enough_left"):
        work_while(
            lambda held: approve_as_seen(held, first, seen[first]),
            lambda held: approve_as_seen(held, second, seen[second]),
            admin,
        )

    assert state_of(admin, first) == "approved"
    assert state_of(admin, second) == "waiting_for_person"
    assert used(admin, order) == [6]


def test_an_order_that_changes_during_the_approval_stops_it(
    vera: TestClient,
    admin: psycopg.Connection,
) -> None:
    _, order = load("Rowan")
    invoice_id = waiting("Rowan", "R-1")
    seen = as_seen(vera, invoice_id)
    [line] = order.lines
    larger = line.model_copy(update={"quantity": Decimal(11)})
    changed = order_of("Rowan", "Rowan", lines=(larger,))

    with pytest.raises(NotAcceptedError, match="have changed"):
        work_while(
            lambda held: load_purchase_order(held, changed),
            lambda held: approve_as_seen(held, invoice_id, seen),
            admin,
        )

    assert state_of(admin, invoice_id) == "waiting_for_person"


def test_a_decision_that_waits_too_long_for_another_can_be_sent_again(
    omar: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load("Sorrel", responsible=OMAR)
    invoice_id = waiting("Sorrel", "S-1")
    seen = as_seen(omar, invoice_id)
    monkeypatch.setattr(core_service, "LONGEST_WAIT_FOR_A_LOCK", "100ms")

    with transaction("a slow program") as connection:
        lock_invoice(connection, invoice_id, SEES_ALL)
        too_late = approve(omar, invoice_id, seen)
    again = approve(omar, invoice_id, seen)

    assert too_late.status_code == 503
    assert "Try again" in too_late.json()["detail"]
    assert again.json()["state"] == "approved"


def locked_out(connection: psycopg.Connection) -> bool:
    [(waiting,)] = connection.execute(
        "SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted",
    )
    return waiting >= core_service.TRANSACTIONS_AT_ONCE


def test_many_who_open_one_invoice_at_once_all_get_it(
    port: int,
    omar: TestClient,
) -> None:
    load("Tansy", responsible=OMAR)
    invoice_id = waiting("Tansy", "T-1")
    core = httpx2.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers=omar.headers,
        limits=httpx2.Limits(max_connections=60),
        timeout=30,
        trust_env=False,
    )

    with core, ThreadPoolExecutor(45) as people:
        with transaction("a slow program") as connection:
            lock_invoice(connection, invoice_id, SEES_ALL)
            opened = [
                people.submit(core.get, f"/invoices/{invoice_id}") for _ in range(45)
            ]
            until(lambda: locked_out(connection) or None, 4, lambda: "Too few wait.")
            health = core.get("/healthz")
        answers = [answer.result().status_code for answer in opened]

    assert health.status_code == 200
    assert answers == [200] * 45


def test_a_rejection_needs_words_and_its_number_can_come_again(
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    load("Spruce", responsible=OMAR)
    first = waiting("Spruce", "S-1")
    seen = as_seen(omar, first)

    without_words = reject(omar, first, "  ")
    rejected = reject(omar, first, "Wrong delivery")
    too_late = [approve(omar, first, seen), reject(omar, first, "Again")]
    opened = omar.get(f"/invoices/{first}").json()
    second = waiting("Spruce", "s 1", document_faults=())

    assert without_words.status_code == 422
    assert rejected.json()["state"] == "rejected"
    assert {answer.status_code for answer in too_late} == {409}
    assert opened["rejected_because"] == "Wrong delivery"
    assert opened["history"][-1]["who"] == f"user {OMAR}"
    assert opened["history"][-1]["new_value"]["rejected_because"] == "Wrong delivery"
    assert state_of(admin, second) == "waiting_for_person"
    assert as_seen(omar, second)["accepted_reasons"] == ["same_number_rejected"]
    assert approve(omar, second).json()["state"] == "approved"


@pytest.mark.parametrize("change", ["loaded", "renamed"])
def test_a_rejected_number_is_found_when_its_supplier_changed_after_the_matching(
    vera: TestClient,
    change: str,
) -> None:
    name = f"Sumac-{change}"
    renamed = supplier_with(name, ACCOUNT).model_copy(update={"name": f"New {name}"})
    if change == "renamed":
        load(name)
    first = waiting(name, "S-1", order_number=f"{name}-none")
    load(name)
    if change == "renamed":
        with transaction("test caller") as connection:
            load_supplier(connection, renamed)

    rejected = reject(vera, first, "Never ordered")
    again = values(name, "s 1", quantity=2)
    if change == "renamed":
        printed = {"supplier": renamed.name, "other_texts": (renamed.name,)}
        again = again.model_copy(update=printed)

    assert rejected.json()["state"] == "rejected"
    assert match_alone(read(again)).reasons == ("same_number_rejected",)


def test_a_rejection_keeps_the_supplier_that_was_renamed_after_the_matching(
    vera: TestClient,
) -> None:
    load("Tulip")
    load("Tulip-2")
    first = waiting("Tulip", "T-1", order_number="PO-Tulip-2")
    renamed = supplier_with("Tulip", ACCOUNT).model_copy(update={"name": "New Tulip"})
    with transaction("test caller") as connection:
        load_supplier(connection, renamed)

    rejected = reject(vera, first, "Never ordered")

    assert rejected.json()["state"] == "rejected"
    again = values("Tulip", "t 1", quantity=2)
    printed = {"supplier": renamed.name, "other_texts": (renamed.name,)}
    from_the_same = again.model_copy(update=printed)
    from_the_other = values("Tulip-2", "t-1", quantity=2)
    assert match_alone(read(from_the_same)).reasons == ("same_number_rejected",)
    assert match_alone(read(from_the_other)).reasons == ()


@pytest.mark.parametrize(
    "fault",
    [DocumentFault.PAYMENT_MADE, DocumentFault.SEVERAL_INVOICES],
)
def test_the_history_says_who_accepted_a_fault_that_a_check_found(
    omar: TestClient,
    fault: DocumentFault,
) -> None:
    name = f"Umbrella-{fault}"
    load(name, responsible=OMAR)
    invoice_id = waiting(name, "U-1", document_faults=(fault,))

    approved = approve(omar, invoice_id)

    [accepted] = [
        change
        for change in omar.get(f"/invoices/{invoice_id}").json()["history"]
        if change["table_name"] == "approvals"
    ]
    assert approved.json()["state"] == "approved"
    assert accepted["who"] == f"user {OMAR}"
    assert accepted["new_value"]["accepted_reasons"] == [fault]


def test_a_credit_note_cannot_be_accepted(omar: TestClient) -> None:
    load("Vine", responsible=OMAR)
    invoice_id = waiting("Vine", "V-1", document_faults=(DocumentFault.CREDIT_NOTE,))

    assert approve(omar, invoice_id).status_code == 409


def test_the_responsible_person_follows_the_order(
    vera: TestClient,
    omar: TestClient,
) -> None:
    load("Teak", responsible=OMAR)
    load("Teak-2")
    invoice_id = waiting("Teak", "T-1")
    path = f"/invoices/{invoice_id}"

    correct(omar, invoice_id, order_number="PO-none")
    without_an_order = vera.get(path).json()["responsible"]
    moved = correct(omar, invoice_id, order_number="PO-Teak-2")

    assert without_an_order == str(OMAR)
    assert moved.status_code == 200
    assert vera.get(path).json()["responsible"] is None
    assert omar.get(path).status_code == 404

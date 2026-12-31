import shutil
from decimal import Decimal
lazy from collections.abc import Iterator
lazy from pathlib import Path

import pytest
from psycopg.sql import SQL, Identifier
lazy import psycopg
lazy from fastapi.testclient import TestClient

from integration.server import ROOT, running_server
from integration.test_approval import approve
from integration.test_matching import ACCOUNT, order_of, read, values
from integration.test_processing import (
    ARGUMENTS,
    SUPPLIER,
    an_invoice,
    copy_the_page,
    drawn,
    email,
)
from invoice_approval.core_service import start as start_the_core_service
from invoice_approval.database import transaction
from invoice_approval.local_mode import PUBLIC_KEY_FILE
from invoice_approval.processing.__main__ import main as process_invoices
from invoice_approval.records import load_purchase_order
from invoice_approval.rules import RULES_VERSION
from status_questions import sample_invoices
from tests.callers import OMAR
from tests.gateway_stand_in import KEY, gateway_stand_in
lazy from integration.server import Server

type Rows = dict[str, list[dict[str, object]]]

UPGRADE = ROOT / "database" / "5-upgrade.sql"
TOTAL = Decimal(10_000)
ADDRESS = {
    "street": "2 Kiln Lane",
    "town": "ZZ-10002 Sorrel",
    "email": "billing@birch.example",
}
TABLES = (
    "suppliers",
    "purchase_orders",
    "purchase_order_lines",
    "emails",
    "attachments",
    "invoices",
    "value_sources",
    "matchings",
    "approvals",
    "exports",
    "history",
)


@pytest.fixture
def earlier_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Server]:
    files = tmp_path / "database"
    shutil.copytree(
        UPGRADE.parent,
        files,
        ignore=shutil.ignore_patterns(UPGRADE.name),
    )
    with running_server(files, "-earlier") as server:
        monkeypatch.setenv("PGPORT", str(server.port))
        monkeypatch.setenv("PGPASSWORD", server.service_password)
        yield server


def rows_of(connection: psycopg.Connection) -> Rows:
    return {
        table: [
            row
            for (row,) in connection.execute(
                SQL("SELECT to_jsonb(saved) FROM {} AS saved ORDER BY id").format(
                    Identifier("invoicing", table),
                ),
            )
        ]
        for table in TABLES
    }


def upgrade(connection: psycopg.Connection) -> None:
    connection.execute(UPGRADE.read_bytes())


def save_a_supplier_as_before(connection: psycopg.Connection, name: str) -> None:
    connection.execute(
        """
        INSERT INTO suppliers (supplier_number, name, bank_account)
        VALUES ('S-Birch', %s, %s)
        """,
        [name, ACCOUNT],
    )


def save_a_first_approval_as_before(connection: psycopg.Connection) -> None:
    connection.execute(
        """
        INSERT INTO matchings (invoice_id, invoice_version, purchase_order_id,
            purchase_order_version, supplier_id, supplier_version, rules_version,
            reasons, picked_for_check)
        SELECT invoices.id, invoices.version, purchase_orders.id,
            purchase_orders.version, suppliers.id, suppliers.version, %s,
            '{total_too_large}', false
        FROM invoices, purchase_orders, suppliers
        """,
        [RULES_VERSION],
    )
    connection.execute(
        """
        UPDATE invoices SET state = 'waiting_for_person', supplier_id = suppliers.id,
            responsible = purchase_orders.responsible
        FROM suppliers, purchase_orders
        """,
    )
    connection.execute(
        """
        INSERT INTO approvals (invoice_id, invoice_version, purchase_order_id,
            purchase_order_version, supplier_id, supplier_version, rules_version,
            accepted_reasons)
        SELECT invoice_id, invoices.version, purchase_order_id,
            purchase_order_version, matchings.supplier_id, supplier_version,
            rules_version, '{texts_not_checked,total_too_large}'
        FROM matchings JOIN invoices ON invoices.id = invoice_id
        """,
    )


def test_an_upgrade_keeps_what_is_saved_and_says_that_no_text_was_checked(
    earlier_server: Server,
    omar: TestClient,
    vera: TestClient,
) -> None:
    price = TOTAL / 10
    [bought] = order_of("Birch", "Birch").lines
    order = order_of(
        "Birch",
        "Birch",
        responsible=OMAR,
        lines=(bought.model_copy(update={"unit_price": price}),),
    )
    invoice = values("Birch", "1")
    [billed] = invoice.lines
    line = billed.model_copy(update={"unit_price": price, "amount": TOTAL})
    with transaction("test caller") as connection:
        save_a_supplier_as_before(connection, "Birch Ltd")
        load_purchase_order(connection, order)
    invoice_id = read(invoice.model_copy(update={"lines": (line,), "total": TOTAL}))
    with transaction("test caller") as connection:
        connection.execute(
            "UPDATE invoices SET read_values = read_values - 'other_texts'",
        )
    with transaction(f"user {OMAR}") as connection:
        save_a_first_approval_as_before(connection)

    with earlier_server.connect_as_admin() as admin:
        admin.autocommit = True
        before = rows_of(admin)
        upgrade(admin)
        upgrade(admin)
        after = rows_of(admin)
    review = vera.get(f"/invoices/{invoice_id}").json()["review"]
    supplier = {
        "supplier_number": "S-Birch",
        "name": "Birch Ltd",
        "bank_account": ACCOUNT,
    }
    first = approve(omar, invoice_id)
    with_address = vera.post("/suppliers", json=supplier | ADDRESS).json()
    approved = approve(vera, invoice_id)
    other_account = supplier | ADDRESS | {"bank_account": "GB00 TEST 0002"}
    changed = vera.post("/suppliers", json=other_account).json()

    [supplier_before] = before["suppliers"]
    [approval_before] = before["approvals"]
    assert all(before[table] for table in TABLES if table != "exports")
    assert after == before | {
        "suppliers": [supplier_before | dict.fromkeys(ADDRESS)],
        "approvals": [approval_before | {"accepted_texts": None}],
    }
    assert review["reasons"] == ["texts_not_checked", "total_too_large"]
    assert review["approved_by"] == []
    assert review["rules_version"] == RULES_VERSION
    assert with_address == supplier_before | ADDRESS
    assert first.json()["state"] == "waiting_for_person"
    assert approved.json()["state"] == "approved"
    assert changed == with_address | {"bank_account": "GB00 TEST 0002", "version": 2}


def test_a_program_that_needs_the_upgrade_says_so_before_it_does_anything(
    earlier_server: Server,
    delivery: TestClient,
    vera: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = an_invoice(62001)
    delivery.post("/emails", json=email((f"{invoice.number}.pdf", drawn(invoice))))
    with transaction("test caller") as connection:
        save_a_supplier_as_before(connection, SUPPLIER.name)
    with earlier_server.connect_as_admin() as admin:
        before = rows_of(admin)
    monkeypatch.setenv("CORE_MODE", "local")
    monkeypatch.setenv(PUBLIC_KEY_FILE, str(tmp_path / "public.pem"))
    supplier = {"supplier_number": "S-1", "name": "Birch Ltd", "bank_account": ACCOUNT}

    with gateway_stand_in(copy_the_page) as gateway:
        monkeypatch.setenv("READING_GATEWAY_URL", gateway.url)
        monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
        for program in (
            lambda: process_invoices(ARGUMENTS),
            lambda: process_invoices([*ARGUMENTS, "--keep-going"]),
            start_the_core_service,
            lambda: sample_invoices.main([]),
        ):
            with pytest.raises(SystemExit, match=r"Run scripts/upgrade-database\.sh"):
                program()
    late = vera.post("/suppliers", json=supplier)
    with earlier_server.connect_as_admin() as admin:
        after = rows_of(admin)
        tries = admin.execute("SELECT count(*) FROM invoicing.reading_turns").fetchone()

    assert gateway.requests == []
    assert tries == (0,)
    assert after == before
    assert late.status_code == 503
    assert "Run scripts/upgrade-database.sh" in late.json()["detail"]

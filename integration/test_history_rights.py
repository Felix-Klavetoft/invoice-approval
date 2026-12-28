import psycopg
import pytest
from psycopg.rows import scalar_row

from integration.test_invoices import arrive
from invoice_approval.database import transaction

FORGED = "VALUES ('Vera', 'invoices', uuidv7(), '{}')"
ATTEMPTS = {
    "insert": f"INSERT INTO history (who, table_name, record_id, new_value) {FORGED}",
    "update": "UPDATE history SET who = 'Vera'",
    "delete": "DELETE FROM history",
    "truncate": "TRUNCATE history",
    "drop": "DROP TABLE history",
    "disable the trigger": "ALTER TABLE invoices DISABLE TRIGGER record_change",
    "skip the triggers": "SET session_replication_role = replica",
    "become the owner": "SET ROLE invoice_owner",
    "make a temporary table": "CREATE TEMPORARY TABLE invoices (id uuid)",
    "make a table": "CREATE TABLE invoicing.invoices_2 (id uuid)",
    "delete an invoice": "DELETE FROM invoices",
    "choose the first state": (
        "INSERT INTO invoices (document_id, state) SELECT id, 'approved' FROM documents"
    ),
    "choose the version": "UPDATE invoices SET version = 1",
    "change a document": "UPDATE documents SET content = 'other'",
    "change a source": "UPDATE value_sources SET sources = '{}'",
    "change an outcome": "UPDATE matchings SET reasons = '{}'",
    "give back what is used": "DELETE FROM purchase_order_line_uses",
    "approve as someone else": "INSERT INTO approvals (who) VALUES ('Vera')",
    "change an approval": "UPDATE approvals SET invoice_version = 1",
    "export without an approval": "INSERT INTO exports (invoice_id) VALUES (uuidv7())",
    "change what is exported": "UPDATE exports SET content = '{}'",
}


@pytest.mark.parametrize("sql", ATTEMPTS.values(), ids=ATTEMPTS)
def test_the_service_cannot_change_the_history_or_go_around_it(
    service: psycopg.Connection,
    sql: str,
) -> None:
    arrive(service, b"rights")

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        service.execute(sql.encode())


def test_a_change_without_a_caller_is_refused() -> None:
    with (
        transaction("") as connection,
        pytest.raises(psycopg.errors.CheckViolation, match="history_who_check"),
    ):
        arrive(connection, b"no caller")


def test_every_table_about_an_invoice_has_its_changes_in_the_history(
    service: psycopg.Connection,
) -> None:
    arrive(service, b"every table")
    service.execute(
        """
        INSERT INTO suppliers (supplier_number, name, bank_account)
        VALUES ('S-every', 'Birch Paper Ltd', 'GB00 TEST 0001');
        INSERT INTO purchase_orders (order_number, supplier_id, currency)
        SELECT 'PO-every', id, 'GBP' FROM suppliers WHERE supplier_number = 'S-every';
        INSERT INTO purchase_order_lines
            (purchase_order_id, line_number, description, quantity, unit_price)
        SELECT id, 1, 'Copy paper A4', 10, 4.50
        FROM purchase_orders WHERE order_number = 'PO-every';
        INSERT INTO purchase_order_line_uses
            (purchase_order_line_id, invoice_id, quantity)
        SELECT purchase_order_lines.id, invoices.id, 1
        FROM invoices JOIN documents ON documents.id = document_id,
            purchase_order_lines JOIN purchase_orders
                ON purchase_orders.id = purchase_order_id
        WHERE content = 'every table' AND order_number = 'PO-every';
        INSERT INTO value_sources (invoice_id, invoice_version, sources)
        SELECT invoices.id, version, '{}'
        FROM invoices JOIN documents ON documents.id = document_id
        WHERE content = 'every table';
        INSERT INTO matchings
            (invoice_id, invoice_version, rules_version, reasons, picked_for_check)
        SELECT invoices.id, version, 1, '{not_readable}', false
        FROM invoices JOIN documents ON documents.id = document_id
        WHERE content = 'every table';
        INSERT INTO approvals (invoice_id, invoice_version, purchase_order_id,
            purchase_order_version, supplier_id, supplier_version, rules_version,
            accepted_reasons)
        SELECT invoices.id, invoices.version, purchase_orders.id,
            purchase_orders.version, purchase_orders.supplier_id, 1, 1, '{}'
        FROM invoices JOIN documents ON documents.id = document_id, purchase_orders
        WHERE content = 'every table' AND order_number = 'PO-every';
        UPDATE invoices SET state = 'waiting_for_person'
        FROM documents WHERE documents.id = document_id AND content = 'every table';
        UPDATE invoices SET state = 'approved', supplier_id = suppliers.id,
            read_values = '{"invoice_number": "17"}'
        FROM documents, suppliers
        WHERE documents.id = document_id AND content = 'every table'
            AND supplier_number = 'S-every';
        """,
    )
    scalars = service.cursor(row_factory=scalar_row)

    in_history = set(
        scalars.execute("SELECT table_name FROM history WHERE who = 'test caller'"),
    )
    tables = set(
        scalars.execute(
            """
            SELECT relname::text FROM pg_class
            WHERE relnamespace = 'invoicing'::regnamespace AND relkind = 'r'
            """,
        ),
    )

    assert in_history == tables - {"history", "reading_turns"}

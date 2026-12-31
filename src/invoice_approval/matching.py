from typing import NamedTuple
lazy from uuid import UUID

from psycopg.rows import class_row, scalar_row
lazy import psycopg
lazy from pydantic import JsonValue

from invoice_approval.database import require_read_committed
from invoice_approval.records import InvoiceState, Record, lock_order_number
from invoice_approval.rules import (
    RULES_VERSION,
    InvoiceValues,
    KnownSupplier,
    LineUse,
    Match,
    Order,
    OrderLine,
    Reason,
    SavedRecords,
    choose_supplier,
    have_one_name,
    is_picked_for_check,
    is_same_account,
    match,
)
from invoice_approval.sources import find_unsure, read_sources

APART_FROM_ORDER_NUMBERS = 1


class Matching(Record):
    invoice_version: int
    purchase_order_id: UUID | None
    purchase_order_version: int | None
    supplier_id: UUID | None
    supplier_version: int | None
    rules_version: int
    reasons: tuple[Reason, ...]
    picked_for_check: bool


class LockedInvoice(NamedTuple):
    id: UUID
    version: int
    read_values: JsonValue


def save_values(
    connection: psycopg.Connection,
    invoice_id: UUID,
    values: InvoiceValues,
) -> bool:
    saved = connection.execute(
        """
        UPDATE invoices SET read_values = %s, state = 'read'
        WHERE id = %s AND state = 'received'
        """,
        [values.model_dump_json(), invoice_id],
    )
    return saved.rowcount == 1


def match_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
) -> Matching | None:
    require_read_committed(connection)
    invoice = (
        connection.cursor(row_factory=class_row(LockedInvoice))
        .execute(
            """
            SELECT id, version, read_values FROM invoices
            WHERE id = %s AND state = 'read' FOR UPDATE
            """,
            [invoice_id],
        )
        .fetchone()
    )
    if invoice is not None:
        values = InvoiceValues.model_validate(invoice.read_values)
        saved = lock_records(connection, invoice_id, values)
        save_match(connection, invoice, saved, match(values, saved))
    return read_matching(connection, invoice_id)


def lock_records(
    connection: psycopg.Connection,
    invoice_id: UUID,
    values: InvoiceValues,
) -> SavedRecords:
    lock_invoice_number(connection, values.invoice_number)
    order = lock_order(connection, values.order_number)
    suppliers = connection.cursor(row_factory=class_row(KnownSupplier)).execute(
        """
        SELECT id, version, name, bank_account, street, town, email,
            coalesce(cleaned(name) = cleaned(%(name)s), false) AS is_named
        FROM suppliers
        WHERE id = %(supplier_of_order)s OR cleaned(name) = cleaned(%(name)s)
        ORDER BY id FOR UPDATE
        """,
        {
            "name": values.supplier,
            "supplier_of_order": None if order is None else order.supplier_id,
        },
    )
    candidates = suppliers.fetchall()
    supplier = choose_supplier(order, candidates)
    supplier_id = None if supplier is None else supplier.id
    [(exists, rejected)] = connection.execute(
        """
        SELECT coalesce(bool_or(state <> 'rejected'), false),
            coalesce(bool_or(state = 'rejected'), false)
        FROM invoices
        WHERE supplier_id = %s AND id <> %s
            AND cleaned(read_values ->> 'invoice_number') = cleaned(%s)
        """,
        [supplier_id, invoice_id, values.invoice_number],
    )
    waits = has_a_waiting_copy(
        connection,
        invoice_id,
        supplier_id,
        values.invoice_number,
    )
    account_changed = has_unapproved_account(connection, supplier_id)
    unsure = find_unsure(values, read_sources(connection, invoice_id))
    return SavedRecords(
        order,
        supplier,
        several_have_the_name=have_one_name(candidates),
        same_number_exists=exists or waits,
        same_number_rejected=rejected,
        account_changed=account_changed,
        unsure_values=unsure,
    )


def lock_invoice_number(
    connection: psycopg.Connection,
    invoice_number: str | None,
) -> None:
    connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(cleaned(%s), %s))",
        [invoice_number, APART_FROM_ORDER_NUMBERS],
    )


def has_a_waiting_copy(
    connection: psycopg.Connection,
    invoice_id: UUID,
    supplier_id: UUID | None,
    invoice_number: str | None,
) -> bool:
    [waits] = connection.cursor(row_factory=scalar_row).execute(
        """
        SELECT EXISTS (
            SELECT FROM invoices AS other
            JOIN suppliers AS supplier ON supplier.id = %s
            LEFT JOIN purchase_orders ON order_number = read_values ->> 'order_number'
            LEFT JOIN suppliers AS of_order ON of_order.id = purchase_orders.supplier_id
            WHERE state = 'waiting_for_person' AND other.id <> %s
                AND cleaned(read_values ->> 'invoice_number') = cleaned(%s)
                AND CASE
                    WHEN of_order.id = supplier.id THEN NOT EXISTS (
                        SELECT FROM suppliers AS named
                        WHERE cleaned(named.name) = cleaned(read_values ->> 'supplier')
                            AND cleaned(named.name) <> cleaned(supplier.name)
                    )
                    ELSE cleaned(supplier.name) = cleaned(read_values ->> 'supplier')
                        AND cleaned(supplier.name)
                            IS DISTINCT FROM cleaned(of_order.name)
                END
        )
        """,
        [supplier_id, invoice_id, invoice_number],
    )
    return waits


def has_unapproved_account(
    connection: psycopg.Connection,
    supplier_id: UUID | None,
) -> bool:
    changes = connection.execute(
        """
        SELECT old_value ->> 'bank_account', new_value ->> 'bank_account',
            NOT EXISTS (
                SELECT FROM approvals JOIN invoices ON invoices.id = invoice_id
                WHERE approvals.supplier_id = history.record_id
                    AND supplier_version >= (new_value ->> 'version')::integer
                    AND state = 'approved' AND invoices.version = invoice_version + 1
            )
        FROM history
        WHERE table_name = 'suppliers' AND record_id = %s
            AND old_value ->> 'bank_account' <> new_value ->> 'bank_account'
        ORDER BY id DESC
        """,
        [supplier_id],
    )
    return next(
        (
            is_unapproved
            for before, after, is_unapproved in changes
            if not is_same_account(before, after)
        ),
        False,
    )


def lock_order(
    connection: psycopg.Connection,
    order_number: str | None,
) -> Order | None:
    lock_order_number(connection, order_number)
    order = connection.execute(
        """
        SELECT id, version, supplier_id, currency, responsible
        FROM purchase_orders WHERE order_number = %s FOR UPDATE
        """,
        [order_number],
    ).fetchone()
    if order is None:
        return None
    order_id, *_ = order
    connection.execute(
        """
        SELECT FROM purchase_order_lines WHERE purchase_order_id = %s
        ORDER BY line_number FOR UPDATE
        """,
        [order_id],
    )
    lines = connection.cursor(row_factory=class_row(OrderLine)).execute(
        """
        SELECT id, description, unit_price, quantity - (
            SELECT coalesce(sum(quantity), 0) FROM purchase_order_line_uses
            WHERE purchase_order_line_id = purchase_order_lines.id
        ) AS quantity_left
        FROM purchase_order_lines WHERE purchase_order_id = %s ORDER BY line_number
        """,
        [order_id],
    )
    return Order(*order, lines=tuple(lines))


def save_match(
    connection: psycopg.Connection,
    invoice: LockedInvoice,
    saved: SavedRecords,
    outcome: Match,
) -> None:
    order, supplier = saved.order, saved.supplier
    goes_through = not outcome.reasons
    connection.execute(
        """
        INSERT INTO matchings (invoice_id, invoice_version, purchase_order_id,
            purchase_order_version, supplier_id, supplier_version, rules_version,
            reasons, picked_for_check)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        [
            invoice.id,
            invoice.version,
            None if order is None else order.id,
            None if order is None else order.version,
            None if supplier is None else supplier.id,
            None if supplier is None else supplier.version,
            RULES_VERSION,
            list(outcome.reasons),
            goes_through and is_picked_for_check(invoice.id),
        ],
    )
    if goes_through:
        approve(connection, invoice.id, saved, outcome.uses)
    else:
        save_state(connection, invoice.id, "waiting_for_person", saved)


def approve(
    connection: psycopg.Connection,
    invoice_id: UUID,
    saved: SavedRecords,
    uses: tuple[LineUse, ...],
) -> None:
    connection.cursor().executemany(
        """
        INSERT INTO purchase_order_line_uses
            (purchase_order_line_id, quantity, invoice_id)
        VALUES (%s, %s, %s)
        """,
        [(*use, invoice_id) for use in uses],
    )
    save_state(connection, invoice_id, "approved", saved)


def save_state(
    connection: psycopg.Connection,
    invoice_id: UUID,
    state: InvoiceState,
    saved: SavedRecords,
    rejected_because: str | None = None,
) -> None:
    order, supplier = saved.order, saved.supplier
    connection.execute(
        """
        UPDATE invoices SET state = %(state)s::invoice_state,
            rejected_because = %(rejected_because)s,
            supplier_id = CASE WHEN %(state)s = 'rejected' AND NOT %(is_named)s
                THEN coalesce(supplier_id, %(supplier_id)s) ELSE %(supplier_id)s END,
            responsible = CASE WHEN %(has_order)s THEN %(responsible)s
                ELSE responsible END
        WHERE id = %(invoice_id)s
        """,
        {
            "state": state,
            "rejected_because": rejected_because,
            "supplier_id": None if supplier is None else supplier.id,
            "is_named": supplier is not None and supplier.is_named,
            "has_order": order is not None,
            "responsible": None if order is None else order.responsible,
            "invoice_id": invoice_id,
        },
    )


def read_matching(
    connection: psycopg.Connection,
    invoice_id: UUID,
) -> Matching | None:
    return (
        connection.cursor(row_factory=class_row(Matching))
        .execute(
            """
            SELECT invoice_version, purchase_order_id, purchase_order_version,
                supplier_id, supplier_version, rules_version, reasons,
                picked_for_check
            FROM matchings WHERE invoice_id = %s
            ORDER BY invoice_version DESC LIMIT 1
            """,
            [invoice_id],
        )
        .fetchone()
    )

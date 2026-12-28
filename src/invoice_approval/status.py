from typing import Literal
lazy from datetime import date, datetime
lazy from uuid import UUID

from psycopg.rows import class_row
lazy import psycopg

from invoice_approval.records import InvoiceState, Record, Text, Viewer
lazy from invoice_approval.rules import Amount, Reason, WrittenDate

MOST_FOUND = 20
MOST_WITH_ONE_NUMBER = 5


class InvoiceSearch(Record):
    supplier: Text | None = None
    state: InvoiceState | None = None
    issued_from: WrittenDate | None = None
    issued_to: WrittenDate | None = None


class NumberSearch(Record):
    invoice_number: Text


class FoundInvoice(Record):
    id: UUID
    state: InvoiceState
    supplier: str | None
    invoice_number: str | None
    date: date | None
    currency: str | None
    total: Amount | None


class Event(Record):
    changed_at: datetime
    who: str
    what: InvoiceState | Literal["approval_given"]
    reasons: tuple[Reason, ...]


class InvoiceStatus(FoundInvoice):
    rejected_because: str | None
    history: tuple[Event, ...]


class Found[Item](Record):
    count: int
    invoices: tuple[Item, ...]


def find_invoices(
    connection: psycopg.Connection,
    viewer: Viewer,
    search: InvoiceSearch,
) -> Found[FoundInvoice]:
    invoices = (
        connection.cursor(row_factory=class_row(FoundInvoice))
        .execute(
            """
            SELECT id, state, read_values ->> 'supplier' AS supplier,
                read_values ->> 'invoice_number' AS invoice_number,
                read_values ->> 'date' AS date, read_values ->> 'currency' AS currency,
                read_values ->> 'total' AS total
            FROM invoices
            WHERE (%(sees_all)s OR responsible = %(user_id)s)
                AND (%(supplier)s::text IS NULL OR strpos(
                    cleaned(read_values ->> 'supplier'),
                    nullif(cleaned(%(supplier)s), '')
                ) > 0)
                AND (%(state)s::invoice_state IS NULL
                    OR state = %(state)s::invoice_state)
                AND (%(issued_from)s::date IS NULL
                    OR (read_values ->> 'date')::date >= %(issued_from)s::date)
                AND (%(issued_to)s::date IS NULL
                    OR (read_values ->> 'date')::date <= %(issued_to)s::date)
            ORDER BY id DESC
            """,
            {**viewer._asdict(), **search.model_dump()},
        )
        .fetchall()
    )
    return Found(count=len(invoices), invoices=tuple(invoices[:MOST_FOUND]))


def show_status(
    connection: psycopg.Connection,
    viewer: Viewer,
    search: NumberSearch,
) -> Found[InvoiceStatus]:
    invoices = (
        connection.cursor(row_factory=class_row(InvoiceStatus))
        .execute(
            """
            SELECT id, state, read_values ->> 'supplier' AS supplier,
                read_values ->> 'invoice_number' AS invoice_number,
                read_values ->> 'date' AS date, read_values ->> 'currency' AS currency,
                read_values ->> 'total' AS total, rejected_because, (
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'changed_at', changed_at, 'who', who,
                        'what', CASE table_name WHEN 'approvals' THEN 'approval_given'
                            ELSE new_value ->> 'state' END,
                        'reasons', coalesce(to_jsonb(reasons), '[]')
                    ) ORDER BY history.id
                )
                FROM history LEFT JOIN matchings ON table_name = 'invoices'
                    AND invoice_id = invoices.id
                    AND invoice_version = (new_value ->> 'version')::integer - 1
                WHERE table_name = 'invoices' AND record_id = invoices.id
                        AND old_value ->> 'state' IS DISTINCT FROM new_value ->> 'state'
                    OR table_name = 'approvals' AND record_id IN (
                        SELECT id FROM approvals WHERE invoice_id = invoices.id
                    )
            ) AS history
            FROM invoices
            WHERE (%(sees_all)s OR responsible = %(user_id)s)
                AND cleaned(read_values ->> 'invoice_number')
                    = nullif(cleaned(%(invoice_number)s), '')
            ORDER BY id DESC
            """,
            {**viewer._asdict(), **search.model_dump()},
        )
        .fetchall()
    )
    return Found(count=len(invoices), invoices=tuple(invoices[:MOST_WITH_ONE_NUMBER]))

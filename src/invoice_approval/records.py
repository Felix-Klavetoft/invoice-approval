import re
from decimal import Decimal
from typing import Annotated, Literal, NamedTuple
lazy from collections.abc import Collection
lazy from datetime import datetime
lazy from uuid import UUID

from psycopg import Rollback
from psycopg.rows import class_row, scalar_row
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    field_validator,
)
lazy import psycopg

from invoice_approval.database import require_read_committed

MOST_LINES = 1000
PLAIN_NUMBER = re.compile(r"[0-9]{1,12}(\.[0-9]{1,4})?")


def exact_number(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str) and PLAIN_NUMBER.fullmatch(value):
        return Decimal(value)
    message = (
        'must be text such as "1250.50", with at most 12 digits before the point'
        " and 4 after it"
    )
    raise ValueError(message)


type Text = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
        pattern=r"^[^\x00-\x1f\x7f-\x9f]+$",
    ),
]
type SavedText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
type ExactNumber = Annotated[Decimal, BeforeValidator(exact_number)]
type Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
type InvoiceState = Literal[
    "received",
    "read",
    "waiting_for_person",
    "approved",
    "rejected",
    "failed",
]


class NotAcceptedError(Exception):
    pass


class Viewer(NamedTuple):
    user_id: UUID | None
    sees_all: bool


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Supplier(Record):
    supplier_number: Text
    name: Text
    bank_account: Text
    street: Text | None = None
    town: Text | None = None
    email: Text | None = None


class SavedSupplier(Supplier):
    id: UUID
    version: int
    supplier_number: SavedText
    name: SavedText
    bank_account: SavedText
    street: SavedText | None = None
    town: SavedText | None = None
    email: SavedText | None = None


class PurchaseOrderLine(Record):
    line_number: Annotated[int, Field(strict=True, gt=0, le=9999)]
    description: Text
    quantity: ExactNumber
    unit_price: ExactNumber


class SavedPurchaseOrderLine(PurchaseOrderLine):
    description: SavedText


class PurchaseOrder(Record):
    order_number: Text
    supplier_number: Text
    currency: Currency
    responsible: UUID | None = None
    lines: Annotated[tuple[PurchaseOrderLine, ...], Field(max_length=MOST_LINES)]

    @field_validator("lines")
    @classmethod
    def has_lines_with_a_number_each(
        cls,
        lines: tuple[PurchaseOrderLine, ...],
    ) -> tuple[PurchaseOrderLine, ...]:
        if not lines:
            message = "an order needs at least one line"
            raise ValueError(message)
        if len({line.line_number for line in lines}) < len(lines):
            message = "two lines have the same line_number"
            raise ValueError(message)
        return lines


class LineBefore(NamedTuple):
    line_number: int
    description: str
    used: Decimal


class SavedPurchaseOrder(Record):
    order_number: SavedText
    supplier_number: SavedText
    currency: Currency
    responsible: UUID | None = None
    lines: tuple[SavedPurchaseOrderLine, ...]
    id: UUID
    version: int


class Change(Record):
    changed_at: datetime
    who: str
    table_name: str
    old_value: dict[str, JsonValue] | None
    new_value: dict[str, JsonValue]


class Invoice(Record):
    id: UUID
    version: int
    document_id: UUID
    place_in_document: int
    state: InvoiceState
    responsible: UUID | None
    rejected_because: str | None
    history: tuple[Change, ...]


def load_supplier(
    connection: psycopg.Connection,
    supplier: Supplier,
    *,
    keep_saved: bool = False,
) -> SavedSupplier:
    connection.execute(
        """
        INSERT INTO suppliers AS saved
            (supplier_number, name, bank_account, street, town, email)
        VALUES (%(supplier_number)s, %(name)s, %(bank_account)s, %(street)s, %(town)s,
            %(email)s)
        ON CONFLICT (supplier_number) DO UPDATE
        SET name = excluded.name, bank_account = excluded.bank_account,
            street = excluded.street, town = excluded.town, email = excluded.email
        WHERE (saved.name, saved.bank_account, saved.street, saved.town, saved.email)
            IS DISTINCT FROM (excluded.name, excluded.bank_account, excluded.street,
                excluded.town, excluded.email)
            AND (NOT %(keep_saved)s OR (
                (saved.name, saved.bank_account)
                    = (excluded.name, excluded.bank_account)
                AND num_nonnulls(saved.street, saved.town, saved.email) = 0
            ))
        """,
        supplier.model_dump() | {"keep_saved": keep_saved},
    )
    [saved] = connection.cursor(row_factory=class_row(SavedSupplier)).execute(
        """
        SELECT id, version, supplier_number, name, bank_account, street, town, email
        FROM suppliers WHERE supplier_number = %s
        """,
        [supplier.supplier_number],
    )
    return saved


def load_purchase_order(
    connection: psycopg.Connection,
    order: PurchaseOrder,
    *,
    keep_saved: bool = False,
    same_product: Collection[int] = (),
) -> SavedPurchaseOrder:
    require_read_committed(connection)
    scalars = connection.cursor(row_factory=scalar_row)
    supplier_id = scalars.execute(
        "SELECT id FROM suppliers WHERE supplier_number = %s",
        [order.supplier_number],
    ).fetchone()
    if supplier_id is None:
        message = f"There is no supplier {order.supplier_number}. Load it first."
        raise NotAcceptedError(message)
    lock_with_waiting_invoices(connection, order.order_number)
    terms_before = connection.execute(
        """
        SELECT supplier_number, currency
        FROM purchase_orders JOIN suppliers ON suppliers.id = supplier_id
        WHERE order_number = %s
        """,
        [order.order_number],
    ).fetchone()
    written = scalars.execute(
        """
        INSERT INTO purchase_orders AS saved
            (order_number, supplier_id, currency, responsible)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (order_number) DO UPDATE
        SET supplier_id = excluded.supplier_id, currency = excluded.currency,
            responsible = excluded.responsible
        WHERE NOT %s AND (saved.supplier_id, saved.currency, saved.responsible)
            IS DISTINCT FROM
            (excluded.supplier_id, excluded.currency, excluded.responsible)
        RETURNING id
        """,
        [
            order.order_number,
            supplier_id,
            order.currency,
            order.responsible,
            keep_saved,
        ],
    ).fetchone()
    [order_id] = scalars.execute(
        "SELECT id FROM purchase_orders WHERE order_number = %s",
        [order.order_number],
    )
    if keep_saved and written is None:
        return read_purchase_order(connection, order_id)
    lines_before = connection.cursor(row_factory=class_row(LineBefore)).execute(
        """
        SELECT line_number, description, (
            SELECT coalesce(sum(quantity), 0) FROM purchase_order_line_uses
            WHERE purchase_order_line_id = purchase_order_lines.id
        ) AS used
        FROM purchase_order_lines WHERE purchase_order_id = %s
        """,
        [order_id],
    )
    before = {line.line_number: line for line in lines_before}
    if (
        terms_before is not None
        and terms_before != (order.supplier_number, order.currency)
        and any(line.used for line in before.values())
    ):
        supplier_before, currency_before = terms_before
        message = (
            f"Order {order.order_number} cannot have the supplier"
            f" {order.supplier_number} and the currency {order.currency}. Approved"
            f" invoices already use it with the supplier {supplier_before} and the"
            f" currency {currency_before}. Load another order with a number of its own."
        )
        raise NotAcceptedError(message)
    left_out = before.keys() - {line.line_number for line in order.lines}
    if left_out:
        message = (
            f"Order {order.order_number} already has line {min(left_out)}. A line is"
            ' never removed. Send it with the quantity "0" to cancel it.'
        )
        raise NotAcceptedError(message)
    for line in order.lines:
        saved = before.get(line.line_number)
        if saved is not None and saved.used:
            refuse_to_change_what_is_used(order, line, saved, same_product)
    connection.cursor().executemany(
        """
        INSERT INTO purchase_order_lines AS saved
            (purchase_order_id, line_number, description, quantity, unit_price)
        VALUES (%(purchase_order_id)s, %(line_number)s, %(description)s,
            %(quantity)s, %(unit_price)s)
        ON CONFLICT (purchase_order_id, line_number) DO UPDATE
        SET description = excluded.description, quantity = excluded.quantity,
            unit_price = excluded.unit_price
        WHERE (saved.description, saved.quantity, saved.unit_price) IS DISTINCT FROM
            (excluded.description, excluded.quantity, excluded.unit_price)
        """,
        [line.model_dump() | {"purchase_order_id": order_id} for line in order.lines],
    )
    connection.execute(
        """
        UPDATE invoices SET responsible = %(responsible)s
        WHERE state = 'waiting_for_person'
            AND read_values ->> 'order_number' = %(order_number)s
            AND responsible IS DISTINCT FROM %(responsible)s
        """,
        {"responsible": order.responsible, "order_number": order.order_number},
    )
    return read_purchase_order(connection, order_id)


def refuse_to_change_what_is_used(
    order: PurchaseOrder,
    line: PurchaseOrderLine,
    saved: LineBefore,
    same_product: Collection[int],
) -> None:
    number = line.line_number
    refused = f"Order {order.order_number} cannot have line {number}"
    use = f"Approved invoices already use {saved.used} of it"
    product = words_of(saved.description)
    moved_to = next(
        (
            other.line_number
            for other in order.lines
            if words_of(other.description) == product
        ),
        None,
    )
    is_same = words_of(line.description) == product or (
        moved_to is None and number in same_product
    )
    if is_same:
        if line.quantity < saved.used:
            message = f"{refused} with the quantity {line.quantity}. {use}."
            raise NotAcceptedError(message)
        return
    advice = (
        "Give another product a line number of its own. If it is the same product"
        " with a corrected name, send the order to"
        f" /purchase-orders?same_product={number}."
        if moved_to is None
        else f"That is line {moved_to} in this order. Send each product with the line"
        " number that it already has."
    )
    message = (
        f'{refused} as "{line.description}". {use} as "{saved.description}". {advice}'
    )
    raise NotAcceptedError(message)


def words_of(description: str) -> list[str]:
    return description.casefold().split()


def lock_with_waiting_invoices(
    connection: psycopg.Connection,
    order_number: str,
) -> None:
    scalars = connection.cursor(row_factory=scalar_row)
    has_all = False
    while not has_all:
        with connection.transaction() as attempt:
            locked = scalars.execute(
                """
                SELECT id FROM invoices
                WHERE state = 'waiting_for_person'
                    AND read_values ->> 'order_number' = %s
                ORDER BY id FOR UPDATE
                """,
                [order_number],
            ).fetchall()
            lock_order_number(connection, order_number)
            [has_all] = scalars.execute(
                """
                SELECT NOT EXISTS (
                    SELECT FROM invoices
                    WHERE state = 'waiting_for_person'
                        AND read_values ->> 'order_number' = %s
                        AND id <> ALL(%s)
                )
                """,
                [order_number, locked],
            )
            if not has_all:
                raise Rollback(attempt)


def lock_order_number(
    connection: psycopg.Connection,
    order_number: str | None,
) -> None:
    connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        [order_number],
    )


def read_purchase_order(
    connection: psycopg.Connection,
    order_id: UUID,
) -> SavedPurchaseOrder:
    lines = connection.cursor(row_factory=class_row(SavedPurchaseOrderLine)).execute(
        """
        SELECT line_number, description, quantity, unit_price
        FROM purchase_order_lines WHERE purchase_order_id = %s ORDER BY line_number
        """,
        [order_id],
    )
    [(version, order_number, supplier_number, currency, responsible)] = (
        connection.execute(
            """
            SELECT purchase_orders.version, order_number, supplier_number, currency,
                responsible
            FROM purchase_orders JOIN suppliers ON suppliers.id = supplier_id
            WHERE purchase_orders.id = %s
            """,
            [order_id],
        )
    )
    return SavedPurchaseOrder(
        id=order_id,
        version=version,
        order_number=order_number,
        supplier_number=supplier_number,
        currency=currency,
        responsible=responsible,
        lines=tuple(lines),
    )


def read_invoice(
    connection: psycopg.Connection,
    invoice_id: UUID,
    viewer: Viewer,
) -> Invoice | None:
    return (
        connection.cursor(row_factory=class_row(Invoice))
        .execute(
            """
            SELECT id, version, document_id, place_in_document, state, responsible,
                rejected_because, (
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'changed_at', changed_at, 'who', who,
                        'table_name', table_name,
                        'old_value', old_value, 'new_value', new_value
                    ) ORDER BY history.id
                )
                FROM history
                WHERE table_name = 'invoices' AND record_id = invoices.id
                    OR table_name = 'approvals' AND record_id IN (
                        SELECT id FROM approvals WHERE invoice_id = invoices.id
                    )
            ) AS history
            FROM invoices
            WHERE id = %(invoice_id)s AND (%(sees_all)s OR responsible = %(user_id)s)
            """,
            {"invoice_id": invoice_id, **viewer._asdict()},
        )
        .fetchone()
    )

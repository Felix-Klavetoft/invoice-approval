lazy from datetime import datetime
lazy from uuid import UUID

from pydantic import BaseModel, JsonValue

HEADER = {
    "supplier": "Supplier",
    "invoice_number": "Invoice number",
    "order_number": "Order number",
    "date": "Date",
    "currency": "Currency",
    "tax": "Tax",
    "total": "Total",
}
CELLS = {
    "description": "Description",
    "quantity": "Quantity",
    "unit_price": "Unit price",
    "amount": "Amount",
}


class WaitingInvoice(BaseModel):
    id: UUID
    supplier: str | None
    invoice_number: str | None
    date: str | None
    currency: str | None
    total: str | None
    waiting_since: datetime
    reasons: tuple[str, ...]


class Line(BaseModel):
    description: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    amount: str | None = None


class Values(BaseModel):
    supplier: str | None = None
    invoice_number: str | None = None
    order_number: str | None = None
    date: str | None = None
    currency: str | None = None
    lines: tuple[Line, ...] = ()
    tax: str | None = None
    total: str | None = None
    bank_accounts: tuple[str, ...] | None = None


class Place(BaseModel):
    page: int
    left: float
    bottom: float
    right: float
    top: float


class Source(BaseModel):
    places: tuple[Place, ...] = ()
    confidence: str | None = None
    missing: str | None = None
    proposed: str | None = None
    corrected_by: str | None = None


class LineSources(BaseModel):
    description: Source | None = None
    quantity: Source | None = None
    unit_price: Source | None = None
    amount: Source | None = None


class Sources(BaseModel):
    supplier: Source | None = None
    invoice_number: Source | None = None
    order_number: Source | None = None
    date: Source | None = None
    currency: Source | None = None
    lines: tuple[LineSources, ...] = ()
    tax: Source | None = None
    total: Source | None = None


class OrderLine(BaseModel):
    line_number: int
    description: str
    quantity: str
    unit_price: str


class PurchaseOrder(BaseModel):
    version: int
    order_number: str
    currency: str
    responsible: UUID | None
    lines: tuple[OrderLine, ...]


class LineLeft(BaseModel):
    line_number: int
    quantity_left: str


class Supplier(BaseModel):
    version: int
    name: str
    bank_account: str


class Review(BaseModel):
    reasons: tuple[str, ...]
    unknown_texts: tuple[str, ...]
    texts_fingerprint: str
    acceptable_reasons: tuple[str, ...]
    can_only_be_rejected: bool
    rules_version: int
    purchase_order: PurchaseOrder | None
    left_on_order: tuple[LineLeft, ...]
    supplier: Supplier | None
    people_needed: int
    approved_by: tuple[str, ...]


class Change(BaseModel):
    changed_at: datetime
    who: str
    table_name: str
    old_value: dict[str, JsonValue] | None
    new_value: dict[str, JsonValue]


class Invoice(BaseModel):
    id: UUID
    version: int
    state: str
    responsible: UUID | None
    rejected_because: str | None
    values: Values | None
    sources: Sources | None
    review: Review | None
    history: tuple[Change, ...]


class Page(BaseModel):
    number: int
    page_count: int
    image: str
    left: float
    bottom: float
    width: float
    height: float
    rotation: int


class Decided(BaseModel):
    state: str


class RefusedFile(BaseModel):
    id: UUID
    sender: str
    subject: str
    received_at: datetime
    file_name: str
    not_accepted_because: str


class RefusedFiles(BaseModel):
    count: int
    attachments: tuple[RefusedFile, ...]

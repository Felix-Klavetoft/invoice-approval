import json
from enum import StrEnum
from hashlib import sha256
from typing import Annotated
lazy from datetime import datetime
lazy from uuid import UUID

from psycopg.rows import class_row, scalar_row
from pydantic import ConfigDict, Field, StringConstraints
lazy import psycopg

from invoice_approval.records import InvoiceState, NotAcceptedError, Record

MAX_REQUEST_BYTES = 50_000_000
MAX_DOCUMENT_BYTES = 10_000_000
MAX_ATTACHMENTS = 50
MAX_SHOWN_CHARACTERS = 200
MOST_REFUSED_LISTED = 100
PDF_HEADER = b"%PDF-"
MAX_BYTES_TO_END_OF_PDF_HEADER = 1024
IDENTIFIER = r"^[!-~]{1,900}$"


class Refusal(StrEnum):
    TOO_LARGE = f"The file is larger than {MAX_DOCUMENT_BYTES // 1_000_000} MB."
    NOT_A_PDF = "The file is not a PDF."


def printable(text: str) -> str:
    return "".join(mark if mark.isprintable() else " " for mark in text)


def shown(text: str) -> str:
    return printable(text[:MAX_SHOWN_CHARACTERS])


type Identifier = Annotated[str, StringConstraints(pattern=IDENTIFIER)]


class Attachment(Record):
    model_config = ConfigDict(val_json_bytes="base64", ser_json_bytes="base64")

    id_in_email: Identifier
    file_name: str
    content: bytes

    def refusal(self) -> Refusal | None:
        if len(self.content) > MAX_DOCUMENT_BYTES:
            return Refusal.TOO_LARGE
        if PDF_HEADER not in self.content[:MAX_BYTES_TO_END_OF_PDF_HEADER]:
            return Refusal.NOT_A_PDF
        return None


class Email(Record):
    message_id: Identifier
    sender: str
    subject: str
    attachments: Annotated[tuple[Attachment, ...], Field(max_length=MAX_ATTACHMENTS)]

    def content_hash(self) -> bytes:
        files = [
            (attachment.file_name, sha256(attachment.content).hexdigest())
            for attachment in self.attachments
        ]
        return sha256(json.dumps([self.sender, self.subject, files]).encode()).digest()


class ReceivedInvoice(Record):
    id: UUID
    state: InvoiceState


class SavedAttachment(Record):
    id: UUID
    id_in_email: str
    file_name: str
    document_id: UUID | None
    not_accepted_because: str | None
    invoices: tuple[ReceivedInvoice, ...]


class SavedEmail(Record):
    id: UUID
    message_id: str
    sender: str
    subject: str
    received_at: datetime
    attachments: tuple[SavedAttachment, ...]


class RefusedAttachment(Record):
    id: UUID
    email_id: UUID
    message_id: str
    sender: str
    subject: str
    received_at: datetime
    file_name: str
    not_accepted_because: str


class RefusedAttachments(Record):
    count: int
    attachments: tuple[RefusedAttachment, ...]


def save_email(connection: psycopg.Connection, email: Email) -> SavedEmail:
    content_hash = email.content_hash()
    email_id = (
        connection.cursor(row_factory=scalar_row)
        .execute(
            """
            INSERT INTO emails (message_id, sender, subject, content_hash)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (message_id) DO NOTHING RETURNING id
            """,
            [
                email.message_id,
                shown(email.sender),
                shown(email.subject),
                content_hash,
            ],
        )
        .fetchone()
    )
    if email_id is not None:
        save_attachments(connection, email_id, email.attachments)
    saved = read_email(connection, email.message_id, content_hash)
    if saved is None:
        message = (
            f"The e-mail {email.message_id} is already saved with another sender,"
            " subject or attachment. Nothing new is saved. To hand in an e-mail that is"
            " attached to it, save that e-mail as a file of its own."
        )
        raise NotAcceptedError(message)
    return saved


def save_attachments(
    connection: psycopg.Connection,
    email_id: UUID,
    attachments: tuple[Attachment, ...],
) -> None:
    contents = {
        sha256(attachment.content).digest(): attachment.content
        for attachment in attachments
        if attachment.refusal() is None
    }
    document_ids = {
        content_hash: save_document(connection, content_hash, contents[content_hash])
        for content_hash in sorted(contents)
    }
    connection.cursor().executemany(
        """
        INSERT INTO attachments (email_id, place_in_email, id_in_email, file_name,
            document_id, not_accepted_because)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        [
            (
                email_id,
                place,
                attachment.id_in_email,
                shown(attachment.file_name),
                document_ids.get(sha256(attachment.content).digest()),
                attachment.refusal(),
            )
            for place, attachment in enumerate(attachments, start=1)
        ],
    )


def save_document(
    connection: psycopg.Connection,
    content_hash: bytes,
    content: bytes,
) -> UUID:
    connection.execute(
        """
        INSERT INTO documents (content) VALUES (%s)
        ON CONFLICT (content_hash) DO NOTHING
        """,
        [content],
    )
    [document_id] = connection.cursor(row_factory=scalar_row).execute(
        "SELECT id FROM documents WHERE content_hash = %s",
        [content_hash],
    )
    connection.execute(
        """
        INSERT INTO invoices (document_id) VALUES (%s)
        ON CONFLICT (document_id, place_in_document) DO NOTHING
        """,
        [document_id],
    )
    return document_id


def read_email(
    connection: psycopg.Connection,
    message_id: str,
    content_hash: bytes,
) -> SavedEmail | None:
    return (
        connection.cursor(row_factory=class_row(SavedEmail))
        .execute(
            """
            SELECT id, message_id, sender, subject, received_at, ARRAY(
                SELECT jsonb_build_object(
                    'id', id, 'id_in_email', id_in_email, 'file_name', file_name,
                    'document_id', document_id,
                    'not_accepted_because', not_accepted_because,
                    'invoices', ARRAY(
                        SELECT jsonb_build_object('id', id, 'state', state)
                        FROM invoices WHERE document_id = attachments.document_id
                        ORDER BY place_in_document
                    )
                )
                FROM attachments WHERE email_id = emails.id ORDER BY place_in_email
            ) AS attachments
            FROM emails WHERE message_id = %s AND content_hash = %s
            """,
            [message_id, content_hash],
        )
        .fetchone()
    )


def list_refused(
    connection: psycopg.Connection,
    before: UUID | None,
) -> RefusedAttachments:
    [refused] = connection.cursor(row_factory=class_row(RefusedAttachments)).execute(
        """
        SELECT count(*) AS count, ARRAY(
            SELECT jsonb_build_object(
                'id', attachments.id, 'email_id', email_id, 'message_id', message_id,
                'sender', sender, 'subject', subject, 'received_at', received_at,
                'file_name', file_name, 'not_accepted_because', not_accepted_because
            )
            FROM attachments JOIN emails ON emails.id = email_id
            WHERE not_accepted_because IS NOT NULL
                AND (%(before)s::uuid IS NULL OR attachments.id < %(before)s::uuid)
            ORDER BY attachments.id DESC LIMIT %(most)s
        ) AS attachments
        FROM attachments WHERE not_accepted_because IS NOT NULL
        """,
        {"before": before, "most": MOST_REFUSED_LISTED},
    )
    return refused

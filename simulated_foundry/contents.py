from hashlib import sha256
lazy from collections.abc import Sequence
lazy from pathlib import Path

from invoice_approval.sample_invoices.answers import InvoiceAnswers, SampleAnswers
from invoice_approval.sample_invoices.folder import ANSWERS
from invoice_approval.sample_invoices.numbers import SeededNumbers
from simulated_foundry.fields import invoice_fields, nested
from simulated_foundry.mistakes import Mistake, NotPlantedError, plant
from simulated_foundry.page_text import Json, lay_out
from simulated_foundry.refusals import ANALYZER

EVERY_FILE = "all"

type Contents = dict[str, Json]


class NotUsableError(Exception):
    pass


def read_folder(folder: Path, mistakes: Sequence[Mistake]) -> Contents:
    paths = sorted((folder / "answers").glob("*.json"))
    if not paths:
        message = f"{folder} has no sample invoices with answers"
        raise NotUsableError(message)
    contents: Contents = {}
    files = {EVERY_FILE}
    for path in paths:
        answers = ANSWERS.validate_json(path.read_bytes())
        if not isinstance(answers, SampleAnswers):
            message = f"{path} is a special case, and its answers have no values"
            raise NotUsableError(message)
        files.add(answers.file)
        pdf = (folder / "invoices" / answers.file).read_bytes()
        planted = [
            Mistake(answers.file, each.field, each.kind)
            for each in mistakes
            if each.file in {answers.file, EVERY_FILE}
        ]
        contents[digest(pdf)] = _content(answers.invoice, pdf, planted)
    if unknown := {each.file for each in mistakes} - files:
        message = f"{folder} has no invoice {min(unknown)}"
        raise NotPlantedError(message)
    return contents


def digest(pdf: bytes) -> str:
    return sha256(pdf).hexdigest()


def _content(
    invoice: InvoiceAnswers,
    pdf: bytes,
    mistakes: Sequence[Mistake],
) -> Json:
    page_text = lay_out(
        [
            invoice.supplier,
            invoice.invoice_number,
            invoice.order_number,
            invoice.date,
            invoice.currency,
            *(
                shown
                for line in invoice.lines
                for shown in (
                    line.item,
                    line.description,
                    line.quantity,
                    line.unit_price,
                    line.amount,
                )
            ),
            invoice.subtotal,
            invoice.tax,
            invoice.total,
            invoice.bank_account,
        ],
    )
    fields = plant(
        mistakes,
        invoice_fields(
            invoice,
            page_text.spots,
            SeededNumbers(int(digest(pdf), 16)),
        ),
    )
    return {
        "path": "input1",
        "markdown": page_text.markdown,
        "fields": nested(fields),
        "kind": "document",
        "startPageNumber": 1,
        "endPageNumber": len(page_text.pages),
        "unit": "inch",
        "pages": page_text.pages,
        "analyzerId": ANALYZER,
        "mimeType": "application/pdf",
    }

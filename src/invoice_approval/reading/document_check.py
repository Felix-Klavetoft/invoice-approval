import sys
from argparse import ArgumentParser
from pathlib import Path
lazy from collections.abc import Sequence

from pydantic import TypeAdapter
from pydantic.dataclasses import dataclass

from invoice_approval.reading.accounts import find_accounts
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.page_picture import Sight, look_at
from invoice_approval.reading.pdf_text import run_within_limits
from invoice_approval.reading.reader import NotFinishedError, NotReadError
from invoice_approval.reading.several_invoices import (
    has_several_invoices,
    names_itself_an_invoice,
)
from invoice_approval.reading.wording import find_faults_in_words
from invoice_approval.rules import DocumentFault
lazy from invoice_approval.reading.pdf_text import PdfDocument


@dataclass(frozen=True)
class DocumentCheck:
    bank_accounts: tuple[str, ...] | None
    document_faults: tuple[DocumentFault, ...] | None


EXIT_CODE_WHEN_STOPPED = 130
NOT_READABLE = DocumentCheck(None, (DocumentFault.NOT_READABLE,))


def check_document(pdf: bytes) -> DocumentCheck:
    try:
        return run_within_limits(_check, pdf)
    except NotFinishedError:
        raise
    except NotReadError:
        return NOT_READABLE


def _check(pdf: PdfDocument) -> DocumentCheck:
    pages, sight = look_at(pdf)
    document = lay_out(pages)
    if not document.rows:
        return NOT_READABLE
    faults = tuple(find_faults_in_words(document))
    if has_several_invoices(document, len(pages)):
        faults = (DocumentFault.SEVERAL_INVOICES, *faults)
    if sight is Sight.TEXT_HIDDEN:
        faults = (DocumentFault.HIDDEN_TEXT, *faults)
    is_shown = sight is Sight.TEXT_SHOWN
    is_known = is_shown and names_itself_an_invoice(document)
    return DocumentCheck(
        bank_accounts=find_accounts(document) if is_shown else None,
        document_faults=faults if faults or is_known else None,
    )


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.reading.document_check",
        description="Find the bank accounts that a PDF invoice names and what is "
        "wrong with the file, and write them as JSON. null means not known.",
    )
    parser.add_argument("invoice", type=Path, help="the PDF file")
    options = parser.parse_args(arguments)
    try:
        pdf = options.invoice.read_bytes()
    except OSError as error:
        parser.error(str(error))
    try:
        check = check_document(pdf)
    except KeyboardInterrupt:
        sys.stderr.write("Stopped.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)
    except NotFinishedError as error:
        sys.exit(f"The file was not checked. {error.why.message}")
    result = TypeAdapter(DocumentCheck).dump_json(check, indent=2)
    sys.stdout.write(result.decode() + "\n")


if __name__ == "__main__":
    main()

from argparse import ArgumentTypeError
from pathlib import Path

from pydantic import TypeAdapter

from invoice_approval.sample_invoices.answers import SampleAnswers, SpecialAnswers
from invoice_approval.sample_invoices.model import PurchaseOrder, Supplier
lazy from invoice_approval.sample_invoices.sample_set import SampleSet

SUPPLIERS = TypeAdapter(tuple[Supplier, ...])
PURCHASE_ORDERS = TypeAdapter(tuple[PurchaseOrder, ...])
ANSWERS = TypeAdapter[SampleAnswers | SpecialAnswers](
    SampleAnswers | SpecialAnswers,
)


def new_or_empty_folder(text: str) -> Path:
    folder = Path(text)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        message = f"{text} already exists and is not an empty folder"
        raise ArgumentTypeError(message)
    return folder


def write_sample_set(sample_set: SampleSet, folder: Path) -> None:
    invoices = folder / "invoices"
    answers = folder / "answers"
    invoices.mkdir(parents=True)
    answers.mkdir()
    (folder / "suppliers.json").write_bytes(
        SUPPLIERS.dump_json(sample_set.suppliers, indent=2),
    )
    (folder / "purchase_orders.json").write_bytes(
        PURCHASE_ORDERS.dump_json(sample_set.purchase_orders, indent=2),
    )
    for sample in sample_set.samples:
        pdf = invoices / sample.answers.file
        pdf.write_bytes(sample.pdf)
        (answers / f"{pdf.stem}.json").write_bytes(
            ANSWERS.dump_json(sample.answers, indent=2),
        )

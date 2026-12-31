import sys
from argparse import ArgumentTypeError
from pathlib import Path
from shutil import copymode
from tempfile import TemporaryDirectory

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
    try:
        is_free = not folder.exists() or (folder.is_dir() and not any(folder.iterdir()))
        is_where_you_are = folder.exists() and folder.samefile(Path.cwd())
    except OSError as error:
        raise ArgumentTypeError(str(error)) from None
    if not is_free:
        message = f"{text} already exists and is not an empty folder"
        raise ArgumentTypeError(message)
    if is_where_you_are:
        message = f"{text} is the folder that you are in. Give a new folder inside it"
        raise ArgumentTypeError(message)
    return folder


def write_sample_set(sample_set: SampleSet, folder: Path) -> None:
    place = folder.resolve()
    beside = place.parent
    beside.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="samples-unfinished-", dir=beside) as unfinished:
        whole = Path(unfinished) / "whole"
        _write_files(sample_set, whole)
        if place.is_dir():
            copymode(place, whole)
            if sys.platform == "win32":
                place.rmdir()
        whole.rename(place)


def _write_files(sample_set: SampleSet, folder: Path) -> None:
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

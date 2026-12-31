import os
import sys
import time
from argparse import ArgumentParser
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
lazy from collections.abc import Mapping, Sequence

from pydantic import TypeAdapter, ValidationError

from invoice_approval.reading.document_check import check_document
from invoice_approval.reading.known_text import (
    OwnCompany,
    find_other_texts,
)
from invoice_approval.reading.reader import (
    Companies,
    InvoiceReading,
    NextStep,
    NotFinishedError,
    NotReadError,
    WhyNotRead,
)
from invoice_approval.reading.readers import add_reader_option, connect
from invoice_approval.reading.settings import SettingsError
from invoice_approval.sample_invoices.answers import SampleAnswers
from invoice_approval.sample_invoices.folder import PURCHASE_ORDERS, SUPPLIERS
from invoice_approval.sample_invoices.layouts import (
    DEVELOPMENT_LAYOUTS,
    HELD_BACK_LAYOUTS,
)
from invoice_approval.sample_invoices.model import BUYER
from invoice_approval.sample_invoices.reading_report.decision import Register
from invoice_approval.sample_invoices.reading_report.progress import (
    Attempt,
    ProgressError,
    Run,
    progress_in,
)
from invoice_approval.sample_invoices.reading_report.provenance import (
    describe_computer,
    find_checksum_of_code,
    find_commit,
    list_versions,
)
from invoice_approval.sample_invoices.reading_report.scores import check
from invoice_approval.sample_invoices.reading_report.text import write_report
lazy from invoice_approval.reading.reader import Reader
lazy from invoice_approval.sample_invoices.reading_report.progress import Progress
lazy from invoice_approval.sample_invoices.reading_report.scores import CheckedInvoice

PROGRAM = "python -m invoice_approval.sample_invoices.reading_report"
SAMPLE = TypeAdapter(SampleAnswers)
OWN = OwnCompany((BUYER.name,), (f"{BUYER.street}, {BUYER.town}",))
TOO_SLOW = (WhyNotRead.GATEWAY_SLOW, WhyNotRead.FOUNDRY_SLOW)
EXIT_CODE_WHEN_STOPPED = 130


class SamplesError(Exception):
    pass


@dataclass(frozen=True)
class Samples:
    companies: Companies
    register: Register
    answers: tuple[SampleAnswers, ...]
    pdfs: Mapping[str, bytes]
    checksum: str


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog=PROGRAM,
        description="Read each sample invoice in a folder, compare it with the "
        "correct answers and write a report. If the program is stopped, the same "
        "command goes on with the invoices that are left.",
        allow_abbrev=False,
    )
    parser.add_argument("samples", type=Path, help="the folder with the invoices")
    parser.add_argument("report", type=Path, help="the new Markdown file to write")
    add_reader_option(parser)
    parser.add_argument(
        "--held-back",
        action="store_true",
        help="read held-back invoices. Do this only when the reading and its "
        "limits are finished",
    )
    options = parser.parse_args(arguments)
    try:
        if options.report.exists():
            parser.error(f"{options.report} already exists")
        connected = connect(options.reader, os.environ)
        samples = _load(options.samples, is_held_back=options.held_back)
        held_back = " --held-back" if options.held_back else ""
        run = Run(
            reader=connected.about,
            command=f"{PROGRAM} <samples> <report> --reader {options.reader}"
            f"{held_back}",
            commit=find_commit(),
            versions=list_versions(),
            computer=describe_computer(),
            samples=f"{len(samples.answers)}, with the checksum {samples.checksum}",
            is_held_back=options.held_back,
            code_checksum=find_checksum_of_code(),
            model_checksum=sha256(connected.model.encode()).hexdigest(),
        )
        with progress_in(Path(f"{options.report}.progress"), run) as progress:
            if options.report.exists():
                if not progress.attempts:
                    progress.delete()
                parser.error(f"{options.report} already exists")
            _read_the_rest(connected.reader, samples, progress)
            _write(options.report, samples, run, progress)
    except BrokenPipeError:
        raise
    except (OSError, SettingsError, SamplesError, ProgressError) as error:
        parser.error(str(error))
    except KeyboardInterrupt:
        sys.stderr.write("Stopped. Run the same command again to go on.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)


def _load(folder: Path, *, is_held_back: bool) -> Samples:
    checksum = sha256()
    suppliers_file = folder / "suppliers.json"
    orders_file = folder / "purchase_orders.json"
    for file in (suppliers_file, orders_file):
        checksum.update(file.read_bytes())
    suppliers = _load_list(suppliers_file, SUPPLIERS)
    orders = _load_list(orders_file, PURCHASE_ORDERS)
    answers: list[SampleAnswers] = []
    pdfs: dict[str, bytes] = {}
    for file in sorted((folder / "answers").glob("*.json")):
        content = file.read_bytes()
        try:
            sample = SAMPLE.validate_json(content)
        except ValidationError:
            message = f"{file} does not have the correct value of each field"
            raise SamplesError(message) from None
        pdf = (folder / "invoices" / sample.file).read_bytes()
        checksum.update(content)
        checksum.update(pdf)
        answers.append(sample)
        pdfs[sample.file] = pdf
    if not answers:
        message = f"{folder} has no answers"
        raise SamplesError(message)
    _check_layouts({sample.layout for sample in answers}, is_held_back=is_held_back)
    return Samples(
        Companies(OWN.names, tuple(supplier.name for supplier in suppliers)),
        Register.of(suppliers, orders),
        tuple(answers),
        pdfs,
        checksum.hexdigest()[:16],
    )


def _load_list[Listed](
    file: Path,
    form: TypeAdapter[tuple[Listed, ...]],
) -> tuple[Listed, ...]:
    try:
        return form.validate_json(file.read_bytes())
    except ValidationError:
        message = f"{file} is not a JSON list of {file.stem.replace('_', ' ')}"
        raise SamplesError(message) from None


def _check_layouts(layouts: set[str], *, is_held_back: bool) -> None:
    if is_held_back and not layouts <= HELD_BACK_LAYOUTS.keys():
        message = "--held-back is only for a folder where every invoice is held back"
        raise SamplesError(message)
    if not is_held_back and not layouts <= DEVELOPMENT_LAYOUTS.keys():
        message = (
            "the folder has held-back invoices. They measure the finished reading. "
            "Add --held-back if that is what you want"
        )
        raise SamplesError(message)


def _read_the_rest(reader: Reader, samples: Samples, progress: Progress) -> None:
    for position, sample in enumerate(samples.answers, start=1):
        if sample.file in progress.attempts:
            continue
        started = time.monotonic()
        result = _read(reader, samples.pdfs[sample.file], samples.companies)
        seconds = time.monotonic() - started
        if isinstance(result, WhyNotRead) and _is_no_fault_of_the_invoice(result):
            sys.exit(
                f"Stopped at {sample.file}. {result.message} The invoices before it "
                "are saved. Run the same command again to go on.",
            )
        progress.add(Attempt.of(sample.file, seconds, result))
        outcome = "not read" if isinstance(result, WhyNotRead) else "read"
        sys.stdout.write(
            f"{position} of {len(samples.answers)}: {sample.file} {outcome}, "
            f"{seconds:.1f} seconds\n",
        )
        sys.stdout.flush()


def _read(
    reader: Reader,
    pdf: bytes,
    companies: Companies,
) -> InvoiceReading | WhyNotRead:
    try:
        return reader.read(pdf, companies)
    except NotReadError as error:
        return error.why


def _is_no_fault_of_the_invoice(why: WhyNotRead) -> bool:
    return why.next_step is not NextStep.SEND_TO_PERSON and why not in TOO_SLOW


def _write(report: Path, samples: Samples, run: Run, progress: Progress) -> None:
    text = write_report(
        run,
        progress.started_at,
        datetime.now(UTC),
        [_check(samples, sample, progress) for sample in samples.answers],
        {file: attempt.seconds for file, attempt in progress.attempts.items()},
    )
    written = _write_beside_others(report, text)
    progress.delete()
    if written != report:
        sys.exit(
            f"{report} was made by another run in the meantime, and is left as it is. "
            f"The report of this run is {written}",
        )
    sys.stdout.write(f"Wrote {report}\n")


def _write_beside_others(report: Path, text: str) -> Path:
    unfinished = report.with_name(f"{token_hex(8)}.new")
    try:
        with unfinished.open("x", encoding="utf-8") as file:
            file.write(text)
        report.touch(exist_ok=False)
    except FileExistsError:
        return unfinished
    except BaseException:
        unfinished.unlink(missing_ok=True)
        raise
    return unfinished.replace(report)


def _check(
    samples: Samples,
    sample: SampleAnswers,
    progress: Progress,
) -> CheckedInvoice:
    result = progress.attempts[sample.file].result
    pdf = samples.pdfs[sample.file]
    other_texts: tuple[str, ...] | None = None
    try:
        of_the_file = check_document(pdf)
        if isinstance(result, InvoiceReading):
            other_texts = find_other_texts(pdf, result, of_the_file.bank_accounts, OWN)
    except NotFinishedError as error:
        sys.exit(
            f"{sample.file} was not checked. {error.why.message} What was read is "
            "saved. Run the same command again to go on.",
        )
    decision = samples.register.decide(result, of_the_file, other_texts)
    return check(sample, result, decision)


if __name__ == "__main__":
    main()

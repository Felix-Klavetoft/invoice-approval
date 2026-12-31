import json
import os
import sys
from argparse import ArgumentParser
from pathlib import Path
lazy from collections.abc import Sequence

from pydantic import BaseModel, TypeAdapter, ValidationError

from invoice_approval.reading.reader import (
    Companies,
    CompaniesError,
    InvoiceReading,
    NotReadError,
)
from invoice_approval.reading.readers import add_reader_option, connect
from invoice_approval.reading.settings import SettingsError


class NamedSupplier(BaseModel):
    name: str


SUPPLIERS = TypeAdapter(tuple[NamedSupplier, ...])
READING = TypeAdapter(InvoiceReading)
EXIT_CODE_WHEN_STOPPED = 130


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.reading",
        description="Read one PDF invoice and write each value with its place "
        "on the page as JSON.",
    )
    parser.add_argument("invoice", type=Path, help="the PDF file")
    parser.add_argument(
        "--suppliers",
        type=Path,
        required=True,
        help="a JSON list of the suppliers, each with its name",
    )
    parser.add_argument(
        "--own-name",
        action="append",
        required=True,
        help="the name of your own company as invoices print it, which is never "
        "the supplier. Repeat the option for each name",
    )
    add_reader_option(parser)
    options = parser.parse_args(arguments)
    try:
        reader = connect(options.reader, os.environ).reader
        suppliers = SUPPLIERS.validate_json(options.suppliers.read_bytes())
        companies = Companies(
            tuple(options.own_name),
            tuple(supplier.name for supplier in suppliers),
        )
        pdf = options.invoice.read_bytes()
    except (OSError, SettingsError, CompaniesError) as error:
        parser.error(str(error))
    except ValidationError:
        parser.error(f"{options.suppliers} is not a JSON list of suppliers")
    try:
        reading = reader.read(pdf, companies)
    except NotReadError as error:
        sys.exit(f"Not read. {error}")
    except KeyboardInterrupt:
        sys.stderr.write("Stopped.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)
    written = READING.dump_json(reading, indent=2, exclude_none=True)
    sys.stdout.write(escape(written.decode()) + "\n")


def escape(text: str) -> str:
    return "".join(
        mark if mark.isprintable() or mark == "\n" else json.dumps(mark)[1:-1]
        for mark in text
    )


if __name__ == "__main__":
    main()

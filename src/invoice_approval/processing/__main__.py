import os
import signal
import sys
import time
from argparse import ArgumentParser
lazy from collections.abc import Sequence

import psycopg

from invoice_approval.database import transaction
from invoice_approval.processing.step import CALLER, process_next
from invoice_approval.processing.turns import count_left
from invoice_approval.reading.reader import Companies, CompaniesError
from invoice_approval.reading.readers import add_reader_option, connect
from invoice_approval.reading.settings import SettingsError
lazy from invoice_approval.reading.reader import Reader

SECONDS_BETWEEN_LOOKS = 5
EXIT_CODE_WHEN_STOPPED = 130


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.processing",
        description="Take each invoice in the state received, the oldest first. Check "
        "its PDF file, read it, match it with its order and save the outcome.",
    )
    parser.add_argument(
        "--own-name",
        action="append",
        required=True,
        help="the name of your own company as invoices print it, which is never "
        "the supplier. Repeat the option for each name",
    )
    add_reader_option(parser)
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="look for new invoices until you stop the program",
    )
    options = parser.parse_args(arguments)
    own_names = tuple(options.own_name)
    try:
        reader = connect(options.reader, os.environ).reader
        Companies(own_names, ())
    except (SettingsError, CompaniesError) as error:
        parser.error(str(error))
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        if options.keep_going:
            keep_going(reader, own_names)
        else:
            has_put_off = process_all(reader, own_names)
            say_what_is_left(has_put_off=has_put_off)
    except psycopg.OperationalError as error:
        sys.exit(f"The database does not answer. Run the program again. {error}")
    except KeyboardInterrupt:
        sys.stderr.write("Stopped.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)


def keep_going(reader: Reader, own_names: tuple[str, ...]) -> None:
    while True:
        try:
            process_all(reader, own_names)
        except psycopg.OperationalError as error:
            sys.stderr.write(f"The database does not answer. {error}\n")
        time.sleep(SECONDS_BETWEEN_LOOKS)


def process_all(reader: Reader, own_names: tuple[str, ...]) -> bool:
    has_put_off = False
    while outcome := process_next(reader, own_names):
        sys.stdout.write(f"{outcome.invoice_id}: {outcome.about}\n")
        sys.stdout.flush()
        if outcome.settings_are_wrong:
            sys.exit("Stopped. Correct the settings of the reader and start again.")
        has_put_off |= outcome.is_put_off
    return has_put_off


def say_what_is_left(*, has_put_off: bool) -> None:
    with transaction(CALLER) as connection:
        left = count_left(connection)
    if not left.invoices:
        return
    message = (
        f"{left.invoices} received and not done. The next can be tried from"
        f" {left.next_try:%Y-%m-%d %H:%M:%S %Z}."
    )
    if has_put_off:
        sys.exit(message)
    sys.stderr.write(f"{message}\n")


if __name__ == "__main__":
    main()

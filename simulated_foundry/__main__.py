import sys
from argparse import ArgumentParser, ArgumentTypeError
from pathlib import Path
lazy from collections.abc import Sequence

import uvicorn
from pydantic import ValidationError

from invoice_approval.approval_page.__main__ import read_port
from simulated_foundry.contents import EVERY_FILE, NotUsableError, read_folder
from simulated_foundry.mistakes import Mistake, MistakeKind, NotPlantedError
from simulated_foundry.service import KEY, KEY_HEADER, Behavior, make_service

HOST = "127.0.0.1"


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m simulated_foundry",
        description="Simulate the invoice reader of Azure Content Understanding on "
        "this computer. Its answers are made from the known answers of sample "
        "invoices. They say nothing about how well the real service reads.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="a folder that python -m invoice_approval.sample_invoices has written",
    )
    parser.add_argument("--port", type=read_port, default=8020)
    parser.add_argument(
        "--running-polls",
        type=_count,
        default=Behavior.running_polls,
        metavar="N",
        help="answer Running to the first N requests for each result (default: 1)",
    )
    parser.add_argument(
        "--too-many-requests",
        type=_count,
        default=Behavior.too_many_requests,
        metavar="N",
        help="answer 429 with Retry-After to the first N POST and the first N GET",
    )
    parser.add_argument(
        "--fail",
        action="store_true",
        help="end each analysis with the status Failed and an error",
    )
    parser.add_argument(
        "--mistake",
        nargs=3,
        action="append",
        default=[],
        metavar=("FILE", "FIELD", "KIND"),
        help=f"plant a mistake in one field of FILE, or of each file with "
        f"{EVERY_FILE}. KIND is {', '.join(MistakeKind)}. Can be repeated",
    )
    options = parser.parse_args(arguments)
    try:
        mistakes = [
            Mistake(file, field, MistakeKind(kind))
            for file, field, kind in options.mistake
        ]
        contents = read_folder(options.folder, mistakes)
    except (NotUsableError, NotPlantedError, OSError, ValidationError) as error:
        parser.error(str(error))
    except ValueError as error:
        parser.error(f"--mistake: {error}")
    behavior = Behavior(options.running_polls, options.too_many_requests, options.fail)
    sys.stdout.write(
        f"Simulation of the documented API of Azure Content Understanding at "
        f"http://{HOST}:{options.port}\n"
        f"The answers are made from the known answers in {options.folder}. "
        f"They say nothing about how well Foundry reads invoices.\n"
        f"Send the made-up key {KEY} in the header {KEY_HEADER}.\n",
    )
    sys.stdout.flush()
    uvicorn.run(make_service(contents, behavior), host=HOST, port=options.port)


def _count(text: str) -> int:
    if not text.isdecimal():
        message = f"{text} is not a whole number from 0"
        raise ArgumentTypeError(message)
    return int(text)


if __name__ == "__main__":
    main()

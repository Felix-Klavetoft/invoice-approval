import sys
from argparse import ArgumentParser, ArgumentTypeError
lazy from collections.abc import Sequence

from invoice_approval.sample_invoices.folder import (
    new_or_empty_folder,
    write_sample_set,
)
from invoice_approval.sample_invoices.layouts import (
    DEVELOPMENT_LAYOUTS,
    HELD_BACK_LAYOUTS,
)
from invoice_approval.sample_invoices.sample_set import make_sample_set


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.sample_invoices",
        description="Write suppliers, purchase orders and PDF invoices, "
        "with the correct answers, to a folder.",
        allow_abbrev=False,
    )
    parser.add_argument("folder", type=new_or_empty_folder)
    parser.add_argument("--count", type=_positive_number, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument(
        "--held-back",
        action="store_true",
        help="use the two layouts that the development set does not have. "
        "These invoices measure the finished reading and confidence, "
        "after the limits are fixed. Never develop or set a limit with them",
    )
    options = parser.parse_args(arguments)
    layouts = HELD_BACK_LAYOUTS if options.held_back else DEVELOPMENT_LAYOUTS
    kind = "held-back invoices" if options.held_back else "invoices"
    sample_set = make_sample_set(options.seed, options.count, layouts)
    try:
        write_sample_set(sample_set, options.folder)
    except OSError as error:
        sys.exit(f"The sample invoices are not written. {error}")
    sys.stdout.write(f"Wrote {options.count} {kind} to {options.folder}\n")


def _positive_number(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        message = f"{text} is not a whole number above 0"
        raise ArgumentTypeError(message)
    return int(text)


if __name__ == "__main__":
    main()

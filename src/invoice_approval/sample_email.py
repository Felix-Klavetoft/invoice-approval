import sys
from argparse import ArgumentParser
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
lazy from collections.abc import Sequence

from invoice_approval.private_files import write_new


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.sample_email",
        description="Write an e-mail file with the given files attached.",
    )
    parser.add_argument("email_file", type=Path)
    parser.add_argument("attached_file", type=Path, nargs="*")
    options = parser.parse_args(arguments)
    if options.email_file.exists():
        parser.error(
            f"{options.email_file} already exists. Hand it in first, or give the new"
            " file another name",
        )
    try:
        write_email(options.email_file, options.attached_file)
    except OSError as error:
        parser.error(str(error))
    sys.stdout.write(f"Wrote {options.email_file}\n")


def write_email(email_file: Path, attached_files: Sequence[Path]) -> None:
    message = EmailMessage()
    message["Message-ID"] = make_msgid(domain="birch.example")
    message["From"] = "Birch Paper Ltd <billing@birch.example>"
    message["To"] = "invoices@oak.example"
    message["Subject"] = "Invoices"
    message.set_content("The invoices are attached.\n")
    for path in attached_files:
        message.add_attachment(
            path.read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=path.name,
        )
    email_file.parent.mkdir(parents=True, exist_ok=True)
    write_new(email_file, message.as_bytes())


if __name__ == "__main__":
    main()

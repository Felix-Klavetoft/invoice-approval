import sys
from argparse import ArgumentParser
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
lazy from collections.abc import Sequence


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.sample_email",
        description="Write an e-mail file with the given files attached.",
    )
    parser.add_argument("email_file", type=Path)
    parser.add_argument("attached_file", type=Path, nargs="*")
    options = parser.parse_args(arguments)
    message = EmailMessage()
    message["Message-ID"] = make_msgid(domain="birch.example")
    message["From"] = "Birch Paper Ltd <billing@birch.example>"
    message["To"] = "invoices@oak.example"
    message["Subject"] = "Invoices"
    message.set_content("The invoices are attached.\n")
    for path in options.attached_file:
        message.add_attachment(
            path.read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=path.name,
        )
    options.email_file.parent.mkdir(parents=True, exist_ok=True)
    with options.email_file.open("xb") as file:
        file.write(message.as_bytes())
    sys.stdout.write(f"Wrote {options.email_file}\n")


if __name__ == "__main__":
    main()

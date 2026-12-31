import os
import sys
from argparse import ArgumentParser
from datetime import UTC, datetime
from pathlib import Path
lazy from collections.abc import Sequence

from pydantic import SecretStr, ValidationError

from invoice_approval.local_issuer import USERS, KeyFileError, claims_of, sign
from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.settings import SettingsError
from invoice_approval.status_agent.__main__ import MODEL_SECONDS
from invoice_approval.status_agent.core import Core, CoreSettings, NoAnswerError
from invoice_approval.status_agent.words import Found, FoundInvoice
from status_questions.report import about_the_run, report
from status_questions.sample_invoices import INVOICES
from status_questions.score import HELD_BACK, QUESTIONS, ask, judge

KNOWN_SET = "Questions that the instructions were corrected with"
HELD_BACK_SET = "Held-back questions, which the instructions were not corrected with"
OTHER_INVOICES = (
    "The core service does not hold exactly the sample invoices. Load them in an empty"
    " database with python -m status_questions.sample_invoices."
)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m status_questions",
        description="Ask the status agent the questions in questions.json, and write a"
        " report that says which answers are right.",
    )
    parser.add_argument("report", type=Path, help="the file to write")
    parser.add_argument(
        "--gateway",
        required=True,
        help="the name and version of the gateway, for the report",
    )
    parser.add_argument(
        "--held-back",
        action="store_true",
        help="also ask the questions in held_back_questions.json",
    )
    parser.add_argument("--url", default=CoreSettings.example, help="the core service")
    parser.add_argument("--key", type=Path, default=Path("test-issuer/private.pem"))
    options = parser.parse_args(arguments)
    if not options.report.parent.is_dir():
        parser.error(f"{options.report.parent} is not a folder")
    try:
        settings = GatewaySettings.from_environment(os.environ)
        cores = {
            name: Core(
                CoreSettings(
                    url=options.url,
                    key=SecretStr(sign(claims_of(user), options.key)),
                ),
            )
            for name, user in USERS.items()
        }
    except (OSError, KeyFileError, SettingsError) as error:
        parser.error(str(error))
    except ValidationError as error:
        [problem] = error.errors(include_input=False)
        parser.error(f"--url: {problem['msg']}")
    model = Gateway(settings.model_copy(update={"seconds": MODEL_SECONDS}))
    today = datetime.now(UTC).date()
    sets = {KNOWN_SET: QUESTIONS}
    if options.held_back:
        sets[HELD_BACK_SET] = HELD_BACK
    try:
        require_the_sample_invoices(cores["vera"])
        judged = {
            name: [
                judge(ask(question, model, cores[question.asked_by], today))
                for question in questions
            ]
            for name, questions in sets.items()
        }
    except NoAnswerError as error:
        sys.exit(f"No report is written. {error}")
    text = report(
        judged,
        about_the_run(
            " --held-back" if options.held_back else "",
            options.gateway,
            settings.model,
        ),
    )
    try:
        options.report.write_text(text, encoding="utf-8")
    except OSError as error:
        sys.stdout.write(text)
        sys.exit(f"The report is shown but not saved. {error}")
    sys.stdout.write(text)


def require_the_sample_invoices(core: Core) -> None:
    found = Found[FoundInvoice].model_validate_json(core.get("/invoices", {}))
    totals = sorted(invoice.total or "" for invoice in found.invoices)
    if totals != sorted(["", *(str(invoice.total) for invoice in INVOICES)]):
        raise NoAnswerError(OTHER_INVOICES)


if __name__ == "__main__":
    main()

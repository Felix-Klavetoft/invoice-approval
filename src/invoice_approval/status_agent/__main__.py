import os
import sys
from argparse import ArgumentParser, ArgumentTypeError
from datetime import UTC, datetime
lazy from collections.abc import Sequence

from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.settings import SettingsError
from invoice_approval.status_agent.agent import StatusAgent
from invoice_approval.status_agent.core import Core, CoreSettings, NoAnswerError

LONGEST_QUESTION = 500
MODEL_SECONDS = 30.0
EXIT_CODE_WHEN_STOPPED = 130


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.status_agent",
        description="Answer one question about the status of invoices. The model behind"
        " your gateway picks what to look up, and the core service decides what you may"
        " see, from the token in the setting CORE_TOKEN.",
    )
    parser.add_argument("question", type=read_question)
    question = parser.parse_args(arguments).question
    try:
        core = Core(CoreSettings.from_environment(os.environ))
        gateway = GatewaySettings.from_environment(os.environ)
    except SettingsError as error:
        parser.error(str(error))
    model = Gateway(gateway.model_copy(update={"seconds": MODEL_SECONDS}))
    try:
        answer = StatusAgent(model, core, datetime.now(UTC).date()).answer(question)
    except NoAnswerError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.stderr.write("Stopped.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)
    sys.stdout.write(f"{answer}\n")


def read_question(text: str) -> str:
    try:
        text.encode()
    except UnicodeEncodeError:
        message = "the question is not text in UTF-8"
        raise ArgumentTypeError(message) from None
    if not text.strip():
        message = "write a question"
        raise ArgumentTypeError(message)
    if len(text) > LONGEST_QUESTION:
        message = f"the question is longer than {LONGEST_QUESTION} characters"
        raise ArgumentTypeError(message)
    return text


if __name__ == "__main__":
    main()

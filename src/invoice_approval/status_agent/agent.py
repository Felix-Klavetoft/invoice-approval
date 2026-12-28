from typing import Protocol
lazy from collections.abc import Mapping
lazy from datetime import date

from pydantic import ValidationError

from invoice_approval.reading.reader import NotReadError, WhyNotRead
from invoice_approval.status_agent.choice import (
    REMINDER,
    NotUsableError,
    ToolCall,
    instructions_on,
    read_choice,
)
from invoice_approval.status_agent.core import NOT_THE_CORE, NoAnswerError
from invoice_approval.status_agent.files import Reply
from invoice_approval.status_agent.words import write

NOT_UNDERSTOOD = (
    "I could not find an answer to that. Ask about one invoice by its number, about the"
    " invoices from a supplier, in a state or from a date, or about what is waiting."
)
TOO_LONG = "The question and the instructions are more than the model can take."


class NotUnderstoodError(NoAnswerError):
    pass


class Model(Protocol):
    def deadline(self) -> float: ...

    def ask(self, instructions: str, text: str, deadline: float) -> str: ...


class Source(Protocol):
    def get(self, path: str, arguments: Mapping[str, str]) -> bytes: ...


class StatusAgent:
    def __init__(self, model: Model, core: Source, today: date) -> None:
        self._model = model
        self._core = core
        self._instructions = instructions_on(today)

    def answer(self, question: str) -> str:
        return "\n\n".join(map(self._follow, self._choose(question)))

    def _choose(self, question: str) -> tuple[ToolCall | Reply, ...]:
        for reminder in ("", f"\n\n{REMINDER}"):
            try:
                answer = self._model.ask(
                    self._instructions + reminder,
                    question,
                    self._model.deadline(),
                )
                return read_choice(answer, question)
            except NotUsableError:
                continue
            except NotReadError as error:
                if error.why is WhyNotRead.TOO_LONG_FOR_MODEL:
                    raise NoAnswerError(TOO_LONG) from None
                if error.why is not WhyNotRead.ANSWER_CUT_OFF:
                    raise NoAnswerError(error.why.message) from None
        raise NotUnderstoodError(NOT_UNDERSTOOD)

    def _follow(self, choice: ToolCall | Reply) -> str:
        if isinstance(choice, Reply):
            return choice.text
        body = self._core.get(choice.tool.path, choice.arguments)
        try:
            return write(choice.tool.name, choice.arguments, body)
        except ValidationError:
            raise NoAnswerError(NOT_THE_CORE) from None

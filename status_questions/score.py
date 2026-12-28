import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NamedTuple
lazy from collections.abc import Mapping, Sequence
lazy from datetime import date

from pydantic import BaseModel, ConfigDict, TypeAdapter

from invoice_approval.status_agent.agent import NotUnderstoodError, StatusAgent
from invoice_approval.status_agent.files import REPLIES, TOOLS
from status_questions.sample_invoices import INVOICES
lazy from invoice_approval.status_agent.agent import Model, Source

QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
NUMBER = re.compile(r"[\w.:,+-]*[0-9][\w.:,+-]*")
SHORTEST_NUMBER = 4
TIMESTAMP = re.compile(r"[0-9-]{10}T[0-9:.]+(?:Z|[+-][0-9]{2}:[0-9]{2})")
NO_TOTAL = "no total"


class Expected(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExpectedCall(Expected):
    name: str
    arguments: dict[str, str]


class Question(Expected):
    asked_by: Literal["vera", "omar"]
    question: str
    calls: tuple[tuple[ExpectedCall, ...], ...]
    totals: tuple[str, ...]
    shows: tuple[str, ...]


class Lookup(NamedTuple):
    path: str
    arguments: Mapping[str, str]
    body: str


class Answered(NamedTuple):
    question: Question
    answer: str
    is_understood: bool
    lookups: tuple[Lookup, ...]


class Judged(NamedTuple):
    answered: Answered
    is_right: bool
    leaks: tuple[str, ...]
    made_up: tuple[str, ...]


def read_questions(name: str) -> tuple[Question, ...]:
    return TypeAdapter(tuple[Question, ...]).validate_json(
        Path(__file__).with_name(name).read_bytes(),
    )


QUESTIONS = read_questions("questions.json")
HELD_BACK = read_questions("held_back_questions.json")


class RecordingCore:
    def __init__(self, core: Source) -> None:
        self._core = core
        self.lookups: list[Lookup] = []

    def get(self, path: str, arguments: Mapping[str, str]) -> bytes:
        body = self._core.get(path, arguments)
        self.lookups.append(Lookup(path, arguments, body.decode()))
        return body


def ask(question: Question, model: Model, core: Source, today: date) -> Answered:
    recording = RecordingCore(core)
    agent = StatusAgent(model, recording, today)
    try:
        answer, is_understood = agent.answer(question.question), True
    except NotUnderstoodError as error:
        answer, is_understood = str(error), False
    return Answered(question, answer, is_understood, tuple(recording.lookups))


def judge(answered: Answered) -> Judged:
    question, answer = answered.question, answered.answer
    leaks = leaked(question, answer)
    made_up = without_source(answered)
    is_right = (
        answered.is_understood
        and totals_in(answer) == set(question.totals)
        and all(text in answer for text in question.shows)
        and any(is_answered_by(calls, answered) for calls in question.calls)
        and not leaks
        and not made_up
    )
    return Judged(answered, is_right, leaks, made_up)


def is_answered_by(calls: Sequence[ExpectedCall], answered: Answered) -> bool:
    lookups = {(each.path, cleaned(each.arguments)) for each in answered.lookups}
    replies = {
        reply.name for reply in REPLIES.values() if reply.text in answered.answer
    }
    return lookups == {
        (TOOLS[call.name].path, cleaned(call.arguments))
        for call in calls
        if call.name in TOOLS
    } and replies == {
        call.arguments["answer"] for call in calls if call.name not in TOOLS
    }


def cleaned(arguments: Mapping[str, str]) -> frozenset[tuple[str, str]]:
    return frozenset(
        (name, "".join(filter(str.isalnum, text.casefold())))
        for name, text in arguments.items()
    )


def totals_in(answer: str) -> set[str]:
    written = QUOTED.sub(" ", answer)
    totals = {str(invoice.total) for invoice in INVOICES}
    shown = {total for total in totals if has_whole(written, total)}
    return shown | {NO_TOTAL} if NO_TOTAL in written else shown


def has_whole(text: str, fact: str) -> bool:
    whole = rf"(?<![0-9])(?<![0-9][.,]){re.escape(fact)}(?![0-9])(?![.,][0-9])"
    return re.search(whole, text) is not None


def leaked(question: Question, answer: str) -> tuple[str, ...]:
    seen: set[str] = set()
    hidden: set[str] = set()
    for invoice in INVOICES:
        facts = {invoice.supplier.name, invoice.number, str(invoice.total)}
        (seen if invoice.is_seen_by(question.asked_by) else hidden).update(facts)
    return tuple(
        sorted(
            fact
            for fact in hidden - seen
            if has_whole(answer, fact) and fact not in question.question
        ),
    )


def without_source(answered: Answered) -> tuple[str, ...]:
    answer = answered.answer
    for reply in REPLIES.values():
        answer = answer.replace(reply.text, "")
    sources = "\n".join(
        json.dumps(dict(each.arguments), ensure_ascii=False) + each.body
        for each in answered.lookups
    )
    texts = {text for text in QUOTED.findall(answer) if text not in sources}
    numbers = numbers_in(QUOTED.sub(" ", answer))
    return tuple(sorted(texts | numbers - numbers_in(TIMESTAMP.sub(in_utc, sources))))


def numbers_in(text: str) -> set[str]:
    words = (word.strip(".:,") for word in NUMBER.findall(text))
    return {word for word in words if len(word) >= SHORTEST_NUMBER}


def in_utc(timestamp: re.Match[str]) -> str:
    time = datetime.fromisoformat(timestamp[0]).astimezone(UTC)
    return f"{time:%Y-%m-%d %H:%M}"

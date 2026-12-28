import json
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx2
from pydantic import BaseModel

from trials.reading import reading, tools
from trials.reading.extract import ROWS

if TYPE_CHECKING:
    from collections.abc import Iterator

URL = "http://127.0.0.1:18000/v1/chat/completions"
ROUNDS = 2
STOP_AFTER_SECONDS = 330
READING_TOKENS = 1024
CALL_TOKENS = 256

type Json = dict[str, object]


class Message(BaseModel):
    content: str


class Choice(BaseModel):
    message: Message
    finish_reason: str


class Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class Completion(BaseModel):
    choices: list[Choice]
    usage: Usage


class Problem(BaseModel):
    code: str
    message: str


class Refusal(BaseModel):
    error: Problem


class Asked(BaseModel):
    kind: Literal["field", "reading", "tool"]
    name: str
    round: int
    status: int
    seconds: float
    content: str = ""
    finish_reason: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Question(BaseModel):
    kind: Literal["field", "reading", "tool"]
    name: str
    round: int
    body: Json


def chat(system: str, user: str, max_tokens: int, **more: object) -> Json:
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    return {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
        **more,
    }


def questions(rows_file: Path) -> Iterator[Question]:
    hello = "Say hello."
    call = {"role": "tool", "tool_call_id": "one", "content": "waiting"}
    bodies: dict[str, Json] = {
        "none": chat(hello, hello, 5),
        "tools": chat(hello, hello, 5, tools=tools.TOOLS),
        "response_format": chat(
            hello,
            hello,
            5,
            response_format={"type": "json_object"},
        ),
        "a message with the role tool": {"messages": [call], "max_tokens": 5},
    }
    for name, body in bodies.items():
        yield Question(kind="field", name=name, round=1, body=body)
    pages = ROWS.validate_json(rows_file.read_bytes())
    for number in range(1, ROUNDS + 1):
        for name, rows in pages.items():
            yield Question(
                kind="reading",
                name=name,
                round=number,
                body=chat(reading.SYSTEM, reading.number_rows(rows), READING_TOKENS),
            )
        for case in tools.CASES:
            yield Question(
                kind="tool",
                name=case.question,
                round=number,
                body=chat(tools.SYSTEM, case.question, CALL_TOKENS),
            )


def ask(client: httpx2.Client, question: Question, model: str) -> Asked:
    started = time.monotonic()
    answer = client.post(URL, json={"model": model, **question.body})
    seconds = round(time.monotonic() - started, 2)
    asked = Asked(
        kind=question.kind,
        name=question.name,
        round=question.round,
        status=answer.status_code,
        seconds=seconds,
    )
    if not answer.is_success:
        error = Refusal.model_validate_json(answer.content).error
        return asked.model_copy(update={"content": f"{error.code}: {error.message}"})
    completion = Completion.model_validate_json(answer.content)
    [choice] = completion.choices
    return asked.model_copy(
        update={
            "content": choice.message.content,
            "finish_reason": choice.finish_reason,
            **completion.usage.model_dump(),
        },
    )


def main() -> None:
    rows_file, answers_file, model = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    key = os.environ["TRIAL_GATEWAY_KEY"]
    started = time.monotonic()
    with (
        httpx2.Client(
            headers={"Authorization": f"Bearer {key}"},
            timeout=130,
            trust_env=False,
        ) as client,
        answers_file.open("w", encoding="utf-8") as answers,
    ):
        for question in questions(rows_file):
            if time.monotonic() - started > STOP_AFTER_SECONDS:
                sys.exit(f"stopped after {STOP_AFTER_SECONDS} seconds")
            asked = ask(client, question, model)
            answers.write(json.dumps(asked.model_dump(), ensure_ascii=False) + "\n")
            answers.flush()
    sys.stdout.write(f"asked for {time.monotonic() - started:.0f} seconds\n")


if __name__ == "__main__":
    main()

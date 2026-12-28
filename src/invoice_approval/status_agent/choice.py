import json
import re
from typing import NamedTuple
lazy from collections.abc import Mapping
lazy from datetime import date

from pydantic import BaseModel, ConfigDict, ValidationError

from invoice_approval.status_agent.files import (
    INSTRUCTIONS,
    REPLIES,
    TOOLS,
    Parameter,
    Parameters,
    Reply,
    Tool,
)

MOST_CALLS = 3
LONGEST_ANSWER = 10_000
OPENING = "<tool_call>"
CALL = re.compile(rf"{OPENING}(.*?)</tool_call>", re.DOTALL)
REPLY = "reply"
ANSWER = "answer"
CHOICE_OF_REPLY = Parameters(
    properties={
        ANSWER: Parameter(
            description=" ".join(
                f"{reply.name}: {reply.when}" for reply in REPLIES.values()
            ),
            enum=tuple(REPLIES),
        ),
    },
    required=(ANSWER,),
)
PARAMETERS = {
    REPLY: CHOICE_OF_REPLY,
    **{name: tool.parameters for name, tool in TOOLS.items()},
}
FIXED_ANSWER = (
    "A fixed answer is a function call too. Never write its name alone:\n"
    f'{OPENING}\n{{"name": "{REPLY}", "arguments":'
    f' {{"{ANSWER}": <{" or ".join(REPLIES)}>}}}}\n</tool_call>'
)
REMINDER = (
    "Your last answer could not be used. Answer only with function calls in the"
    " format above, and give each argument as the person wrote it."
    f" {FIXED_ANSWER}"
)


class ToolCall(NamedTuple):
    tool: Tool
    arguments: Mapping[str, str]


class WrittenCall(BaseModel):
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)

    name: str
    arguments: dict[str, str | None] = {}


class NotUsableError(Exception):
    pass


def instructions_on(today: date) -> str:
    functions = [
        *((tool.name, tool.description, tool.parameters) for tool in TOOLS.values()),
        (REPLY, "Answer with a fixed text when no tool fits.", CHOICE_OF_REPLY),
    ]
    signatures = "\n".join(
        json.dumps(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": parameters.model_dump(mode="json", exclude_none=True),
                },
            },
        )
        for name, description, parameters in functions
    )
    return (
        f"{INSTRUCTIONS}\nToday is {today}.\n\nAnswer only with function calls, at most"
        f" {MOST_CALLS}. Another program runs them and writes the answer. Nothing else"
        " that you write is shown.\n\n# Tools\n\nYou may call one or more functions to"
        " assist with the user query.\n\nYou are provided with function signatures"
        f" within <tools></tools> XML tags:\n<tools>\n{signatures}\n</tools>\n\nFor"
        " each function call, return a json object with function name and arguments"
        f" within {OPENING}</tool_call> XML tags:\n{OPENING}\n"
        '{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>\n\n'
        f"{FIXED_ANSWER}"
    )


def read_choice(answer: str, question: str) -> tuple[ToolCall | Reply, ...]:
    calls = answer.count(OPENING)
    if len(answer) > LONGEST_ANSWER or not 0 < calls <= MOST_CALLS:
        raise NotUsableError
    written = CALL.findall(answer)
    if len(written) != calls:
        raise NotUsableError
    return tuple(read_call(call, question) for call in written)


def read_call(written: str, question: str) -> ToolCall | Reply:
    try:
        call = WrittenCall.model_validate_json(written)
    except ValidationError:
        raise NotUsableError from None
    parameters = PARAMETERS.get(call.name)
    if parameters is None:
        raise NotUsableError
    given = {name: text for name, text in call.arguments.items() if text}
    if not parameters.properties.keys() >= given.keys() >= set(parameters.required):
        raise NotUsableError
    for name, text in given.items():
        if not fits(text, parameters.properties[name], question):
            raise NotUsableError
    if call.name == REPLY:
        return REPLIES[given[ANSWER]]
    return ToolCall(TOOLS[call.name], given)


def fits(text: str, parameter: Parameter, question: str) -> bool:
    if parameter.enum is not None:
        return text in parameter.enum
    if parameter.format == "date":
        return is_date(text)
    return stands_in(text, question)


def is_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def stands_in(text: str, question: str) -> bool:
    whole = rf"(?<!\w)(?<!\w[-./]){re.escape(text)}(?!\w)(?![-./]\w)"
    return re.search(whole, question, re.IGNORECASE) is not None

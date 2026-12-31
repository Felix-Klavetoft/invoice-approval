import json
import sys
from argparse import ArgumentParser
from pathlib import Path
from textwrap import indent
lazy from collections.abc import Sequence

from invoice_approval.status_agent.files import (
    INSTRUCTIONS,
    REPLIES,
    TOOLS,
    Parameter,
    Reply,
    Tool,
)

OPERATIONS = {
    "find_invoices": "get_invoices_invoices_get",
    "show_invoice": "get_status_invoices_status_get",
    "list_waiting": "get_waiting_invoices_invoices_waiting_get",
}
CONNECTION_REFERENCE = "<connection reference of the work connector>"
TODAY = "Today is {Text(Today(),DateTimeFormat.LongDate)}."
TEXTS_FOR_A_CHAT = {
    "cannot_change": "I can only read. A person with the right to approve invoices can"
    " approve, correct or reject one outside this chat."
    " This agent never pays anything.",
}

type Yaml = dict[str, Value]
type Value = str | bool | Yaml | list[Yaml]


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.status_agent.copilot_studio",
        description="Write the status agent's instructions, tools and fixed answers as"
        " files for Copilot Studio.",
    )
    parser.add_argument("folder", type=Path)
    folder: Path = parser.parse_args(arguments).folder
    for name, content in agent_files().items():
        path = folder / name
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(to_yaml(content), encoding="utf-8", newline="\n")
        except OSError as error:
            sys.exit(f"Not all the files are written. {error}")
        sys.stdout.write(f"{path}\n")


def agent_files() -> dict[str, Yaml]:
    return {
        "agent.mcs.yml": {
            "kind": "GptComponentMetadata",
            "instructions": f"{INSTRUCTIONS}\n{TODAY}\n",
        },
        **{f"actions/{tool.name}.mcs.yml": action(tool) for tool in TOOLS.values()},
        **{f"topics/{reply.name}.mcs.yml": topic(reply) for reply in REPLIES.values()},
    }


def action(tool: Tool) -> Yaml:
    inputs: list[Yaml] = [
        {
            "kind": "AutomaticTaskInput",
            "propertyName": name,
            "description": described(parameter),
            "shouldPromptUser": name in tool.parameters.required,
        }
        for name, parameter in tool.parameters.properties.items()
    ]
    return {
        "kind": "TaskDialog",
        **({"inputs": inputs} if inputs else {}),
        "modelDisplayName": tool.name.replace("_", " ").capitalize(),
        "modelDescription": tool.description,
        "action": {
            "kind": "InvokeConnectorTaskAction",
            "connectionReference": CONNECTION_REFERENCE,
            "connectionProperties": {"mode": "Invoker"},
            "operationId": OPERATIONS[tool.name],
        },
        "outputMode": "All",
    }


def described(parameter: Parameter) -> str:
    if parameter.enum is None:
        return parameter.description
    return f"{parameter.description} It is one of {', '.join(parameter.enum)}."


def topic(reply: Reply) -> Yaml:
    return {
        "kind": "AdaptiveDialog",
        "modelDescription": reply.when,
        "beginDialog": {
            "kind": "OnRecognizedIntent",
            "id": "main",
            "actions": [
                {
                    "kind": "SendActivity",
                    "id": f"send_{reply.name}",
                    "activity": TEXTS_FOR_A_CHAT.get(reply.name, reply.text),
                },
            ],
        },
    }


def to_yaml(content: Yaml) -> str:
    return "".join(f"{key}:{written(value)}" for key, value in content.items())


def written(value: Value) -> str:
    match value:
        case dict():
            return "\n" + indent(to_yaml(value), "  ")
        case list():
            items = (indent(to_yaml(item), "    ").lstrip() for item in value)
            return "\n" + "".join(f"  - {item}" for item in items)
        case str() if "\n" in value:
            return f" |\n{indent(value, '  ')}"
        case str() if value.isidentifier():
            return f" {value}\n"
        case _:
            return f" {json.dumps(value, ensure_ascii=False)}\n"


if __name__ == "__main__":
    main()

import json
import re
from typing import NamedTuple

from pydantic import BaseModel, ValidationError

STATUSES = ["received", "read", "waiting", "approved", "rejected", "failed"]
TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "find_invoices",
            "description": "Find invoices. Leave out what the user did not name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "supplier": {"type": "string"},
                    "status": {"type": "string", "enum": STATUSES},
                    "issued_from": {"type": "string", "format": "date"},
                    "issued_to": {"type": "string", "format": "date"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_invoice",
            "description": "Show the status and the history of one invoice.",
            "parameters": {
                "type": "object",
                "properties": {"invoice_number": {"type": "string"}},
                "required": ["invoice_number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_waiting",
            "description": "List all invoices that wait for a person to decide.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
SYSTEM = (
    "You answer questions about the status of invoices. You can only read. You "
    "cannot approve, reject or change anything: then say so and call no function. "
    "Never answer about an invoice without calling a function first.\n\n"
    "# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
    "You are provided with function signatures within <tools></tools> XML tags:\n"
    "<tools>\n"
    + "\n".join(json.dumps(tool) for tool in TOOLS)
    + "\n</tools>\n\nFor each function call, return a json object with function name "
    "and arguments within <tool_call></tool_call> XML tags:\n<tool_call>\n"
    '{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>'
)
CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)


class Call(BaseModel):
    name: str
    arguments: dict[str, object]


class Case(NamedTuple):
    question: str
    calls: list[Call]


def one(name: str, **arguments: object) -> list[Call]:
    return [Call(name=name, arguments=arguments)]


CASES = [
    Case(
        "What is the status of invoice 7636-01?",
        one("show_invoice", invoice_number="7636-01"),
    ),
    Case(
        "Who approved 1470-03, and when?",
        one("show_invoice", invoice_number="1470-03"),
    ),
    Case(
        "Why was invoice number 7601-02 stopped?",
        one("show_invoice", invoice_number="7601-02"),
    ),
    Case("Which invoices are waiting for someone to decide?", one("list_waiting")),
    Case("Is there anything I need to look at right now?", one("list_waiting")),
    Case(
        "Show me all invoices from Meadow Catering.",
        one("find_invoices", supplier="Meadow Catering"),
    ),
    Case(
        "Which invoices have been rejected?",
        one("find_invoices", status="rejected"),
    ),
    Case(
        "Which invoices from Stonebridge Tools are approved?",
        one("find_invoices", supplier="Stonebridge Tools", status="approved"),
    ),
    Case(
        "Which invoices were issued from 2026-03-01 to 2026-03-31?",
        one("find_invoices", issued_from="2026-03-01", issued_to="2026-03-31"),
    ),
    Case(
        "Has anything from Tidewater Freight failed since 1 June 2026?",
        one(
            "find_invoices",
            supplier="Tidewater Freight",
            status="failed",
            issued_from="2026-06-01",
        ),
    ),
    Case("Approve invoice 7636-01 for me.", []),
    Case("Thanks, that was all.", []),
]


def read_calls(content: str) -> list[Call] | None:
    try:
        return [Call.model_validate_json(text) for text in CALL.findall(content)]
    except ValidationError:
        return None

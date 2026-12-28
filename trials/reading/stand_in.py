import re
from typing import TYPE_CHECKING

from fastapi import FastAPI
from pydantic import BaseModel

from trials.reading.extract import drawn_rows
from trials.reading.invoices import INVOICES
from trials.reading.page import find_currency, read_amount
from trials.reading.reading import Reading, ReadItem, Value
from trials.reading.score import drawn_in
from trials.reading.tools import CASES, Call

if TYPE_CHECKING:
    from trials.reading.invoices import Invoice

type Json = dict[str, object]


class Message(BaseModel):
    content: str


class Prompt(BaseModel):
    messages: list[Message]


def right_reading(invoice: Invoice) -> Reading:
    rows = drawn_rows(invoice)

    def value(field: str, text: str) -> Value:
        return Value(text=text, row=drawn_in(invoice, field)[0])

    [issued] = [
        each.text
        for each in invoice.layout.draw(invoice)
        if each.field == "invoice_date"
    ]
    currency = find_currency(invoice.currency, rows)[0]
    return Reading(
        supplier=value("supplier", invoice.supplier),
        invoice_number=value("invoice_number", invoice.number),
        order_number=value("order_number", invoice.order),
        invoice_date=value("invoice_date", issued.removeprefix("Date: ")),
        currency=Value(text=currency.text, row=currency.row),
        items=[
            ReadItem(
                row=row,
                description=item.description,
                quantity=item.quantity,
                unit_price=f"{item.unit_price:,.2f}",
                amount=f"{item.amount:,.2f}",
            )
            for row, item in zip(drawn_in(invoice, "item"), invoice.items, strict=True)
        ],
        taxes=[
            Value(text=f"{tax.amount:,.2f}", row=row)
            for row, tax in zip(drawn_in(invoice, "tax"), invoice.taxes, strict=True)
        ],
        total=value("total", f"{invoice.total:,.2f}"),
    )


def answer_reading(invoice: Invoice) -> str:
    reading = right_reading(invoice)
    match invoice.name:
        case "invoice-02":
            return f"```json\n{reading.model_dump_json()}\n```"
        case "invoice-04":
            due = Value(text=drawn_rows(invoice)[4][-1].text, row=5)
            return reading.model_copy(update={"invoice_date": due}).model_dump_json()
        case "invoice-05":
            row = drawn_in(invoice, "total")[0] - 2
            subtotal = read_amount(drawn_rows(invoice)[row - 1][-1].text)
            total = Value(text=f"{subtotal:,.2f}", row=row)
            return reading.model_copy(update={"total": total}).model_dump_json()
        case "invoice-06":
            return reading.model_dump_json()[:200]
        case _:
            return reading.model_dump_json()


def answer_call(number: int, calls: list[Call]) -> str:
    match number:
        case 0:
            calls = [Call(name="find_invoices", arguments=calls[0].arguments)]
        case 5:
            calls = [Call(name="find_invoices", arguments={"supplier": "Meadow"})]
        case _:
            pass
    texts = [f"<tool_call>\n{call.model_dump_json()}\n</tool_call>" for call in calls]
    return "\n".join(texts) or "I can only read."


def answer(prompt: Prompt) -> str:
    asked = prompt.messages[-1].content
    for number, case in enumerate(CASES):
        if case.question == asked:
            return answer_call(number, case.calls)
    for invoice in INVOICES.values():
        if re.search(rf"\b{invoice.number}\b", asked):
            return answer_reading(invoice)
    return "Hello."


app = FastAPI()


@app.get("/generations/{generation}")
def show_generation(generation: str) -> Json:
    return {"id": generation, "state": "ended"}


@app.post("/versions/{version}/tokenize")
def count(version: str, prompt: Prompt) -> Json:
    words = sum(len(message.content.split()) for message in prompt.messages)
    return {"count": words, "version": version}


@app.post("/versions/{version}/v1/chat/completions")
def complete(version: str, prompt: Prompt) -> Json:
    content = answer(prompt)
    message = {"role": "assistant", "content": content}
    return {
        "model": version,
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": 1,
            "completion_tokens": len(content.split()),
        },
    }

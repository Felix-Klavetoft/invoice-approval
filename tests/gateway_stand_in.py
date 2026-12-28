import json
import sys
from argparse import ArgumentParser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from typing import Any, NamedTuple
lazy from collections.abc import Callable, Generator

from pydantic import TypeAdapter

from invoice_approval.sample_invoices.answers import SampleAnswers
lazy from invoice_approval.sample_invoices.answers import (
    InvoiceAnswers,
    LineAnswers,
    Shown,
)

MESSAGES = TypeAdapter(list[dict[str, str]])
KEY = "made-up-key-of-the-stand-in"
EMPTY_ANSWER: dict[str, Any] = {
    "supplier": None,
    "invoice_number": None,
    "order_number": None,
    "invoice_date": None,
    "currency": None,
    "items": [],
    "taxes": [],
    "total": None,
}


class Request(NamedTuple):
    path: str
    authorization: str | None
    body: dict[str, object]

    @property
    def instructions(self) -> str:
        [instructions, _] = MESSAGES.validate_python(self.body["messages"])
        return instructions["content"]

    @property
    def numbered_text(self) -> str:
        [_, page] = MESSAGES.validate_python(self.body["messages"])
        return page["content"]

    @property
    def rows(self) -> dict[int, str]:
        return {
            int(number): text
            for line in self.numbered_text.splitlines()
            for number, _, text in [line.partition(": ")]
        }


class Reply(NamedTuple):
    status: int
    body: str
    location: str | None = None
    encoding: str | None = None
    is_never_sent: bool = False


def completion(content: str, finish_reason: str = "stop") -> Reply:
    message = {"role": "assistant", "content": content}
    choice = {"index": 0, "message": message, "finish_reason": finish_reason}
    return Reply(200, json.dumps({"model": "made-up", "choices": [choice]}))


def refusal(status: int, code: str) -> Reply:
    return Reply(status, json.dumps({"error": {"code": code, "message": KEY}}))


class StandIn:
    def __init__(self, reply: Callable[[Request], Reply]) -> None:
        self.reply = reply
        self.requests: list[Request] = []
        self.has_ended = Event()
        self.url = ""


@contextmanager
def gateway_stand_in(reply: Callable[[Request], Reply]) -> Generator[StandIn]:
    stand_in = StandIn(reply)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            request = Request(
                self.path,
                self.headers["Authorization"],
                json.loads(self.rfile.read(length)),
            )
            stand_in.requests.append(request)
            answer = stand_in.reply(request)
            if answer.is_never_sent:
                stand_in.has_ended.wait()
                return
            body = answer.body.encode()
            self.send_response(answer.status)
            if answer.location:
                self.send_header("Location", answer.location)
            if answer.encoding:
                self.send_header("Content-Encoding", answer.encoding)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_request(self, code: object = "-", size: object = "-") -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    stand_in.url = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield stand_in
    finally:
        stand_in.has_ended.set()
        server.shutdown()
        server.server_close()
        thread.join()


def right_part(shown: InvoiceAnswers, request: Request) -> dict[str, Any]:
    if '"items"' not in request.instructions:
        whole = json.loads(right_content(shown, request))
        return {key: value for key, value in whole.items() if key != "items"}
    if '"supplier"' in request.instructions:
        return json.loads(right_content(shown, request))
    items: list[dict[str, Any]] = []
    left = list(shown.lines)
    for number, text in request.rows.items():
        cells = text.split(" | ")
        for line in left:
            if line.description.text in cells:
                items.append(_copy_line(line, number))
                left.remove(line)
                break
    return {"items": items}


def right_content(shown: InvoiceAnswers, request: Request) -> str:
    def copied(value: Shown[Any]) -> dict[str, Any]:
        return {"text": value.text, "row": 1}

    answer = {
        "supplier": copied(shown.supplier),
        "invoice_number": copied(shown.invoice_number),
        "order_number": copied(shown.order_number),
        "invoice_date": copied(shown.date),
        "currency": copied(shown.currency),
        "items": [_copy_line(line, 1) for line in shown.lines],
        "taxes": [
            {"text": text, "row": number}
            for number, text in request.rows.items()
            if text.casefold().startswith("tax")
        ],
        "total": copied(shown.total),
    }
    return json.dumps(answer)


def right_answer(shown: InvoiceAnswers, request: Request) -> Reply:
    return completion(json.dumps(right_part(shown, request)))


def _copy_line(line: LineAnswers, row: int) -> dict[str, Any]:
    return {
        "row": row,
        "description": line.description.text,
        "quantity": line.quantity.text,
        "unit_price": line.unit_price.text,
        "amount": line.amount.text,
    }


def main() -> None:
    parser = ArgumentParser(
        prog="python -m tests.gateway_stand_in",
        description="Take the gateway's place on this computer, and give the right "
        "answer for each sample invoice in a folder.",
    )
    parser.add_argument("samples", type=Path)
    folder = parser.parse_args().samples / "answers"
    adapter = TypeAdapter(SampleAnswers)
    samples = [adapter.validate_json(file.read_bytes()) for file in folder.iterdir()]
    by_number = {
        sample.invoice.invoice_number.text: sample.invoice for sample in samples
    }

    asked_about: list[InvoiceAnswers] = []

    def reply(request: Request) -> Reply:
        words = request.numbered_text.split()
        asked_about.extend(by_number[word] for word in words if word in by_number)
        return right_answer(asked_about[-1], request)

    with gateway_stand_in(reply) as stand_in:
        sys.stdout.write(f"url={stand_in.url}\n")
        sys.stdout.flush()
        Event().wait()


if __name__ == "__main__":
    main()

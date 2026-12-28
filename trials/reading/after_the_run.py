import sys
from pathlib import Path
from typing import TYPE_CHECKING

from trials.reading.ask import Asked
from trials.reading.extract import ROWS
from trials.reading.invoices import INVOICES
from trials.reading.page import holds, read_amount, row_text
from trials.reading.reading import read_answer
from trials.reading.score import share
from trials.reading.tools import CASES, Call, read_calls

if TYPE_CHECKING:
    from collections.abc import Iterable

    from trials.reading.page import Row


def is_tax_right(asked: Asked, rows: list[Row]) -> bool:
    reading = read_answer(asked.content).reading
    named = {tax.row for tax in reading.taxes} if reading else set[int]()
    amounts = [
        read_amount(row_text(rows[number - 1]))
        for number in named
        if 0 < number <= len(rows)
    ]
    found = sum(amount for amount in amounts if amount is not None)
    return found == INVOICES[asked.name].tax


def is_supplier_right(asked: Asked) -> bool:
    reading = read_answer(asked.content).reading
    if reading is None or reading.supplier is None:
        return False
    register = {invoice.supplier for invoice in INVOICES.values()}
    named = {name for name in register if holds(reading.supplier.text, name)}
    return named == {INVOICES[asked.name].supplier}


def without_empty(calls: list[Call]) -> list[Call]:
    return [
        Call(
            name=call.name,
            arguments={
                name: value for name, value in call.arguments.items() if value != ""
            },
        )
        for call in calls
    ]


def count_same(answers: list[Asked]) -> str:
    rounds = [
        {asked.name: asked.content for asked in answers if asked.round == number}
        for number in (1, 2)
    ]
    same = sum(rounds[1].get(name) == content for name, content in rounds[0].items())
    return share(same, len(rounds[0]))


def report(answers: list[Asked], pages: dict[str, list[Row]]) -> Iterable[str]:
    readings = [asked for asked in answers if asked.kind == "reading"]
    calls = [asked for asked in answers if asked.kind == "tool"]
    wanted = {case.question: case.calls for case in CASES}
    taxes = sum(is_tax_right(asked, pages[asked.name]) for asked in readings)
    suppliers = sum(is_supplier_right(asked) for asked in readings)
    given = [(asked, read_calls(asked.content)) for asked in calls]
    full = sum(
        made is not None and without_empty(made) == wanted[asked.name]
        for asked, made in given
    )
    yield "decided after the run, from the same answers"
    yield f"invoices with the same answer in both rounds: {count_same(readings)}"
    yield f"questions with the same answer in both rounds: {count_same(calls)}"
    yield (
        "tax right when code takes it from the named rows: "
        f"{share(taxes, len(readings))}"
    )
    yield (
        "supplier right when matched with the ten names: "
        f"{share(suppliers, len(readings))}"
    )
    yield (
        "tool calls right when empty arguments are left out: "
        f"{share(full, len(calls))}"
    )


def main() -> None:
    folder = Path(sys.argv[1])
    lines = (folder / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    answers = [Asked.model_validate_json(line) for line in lines]
    pages = ROWS.validate_json((folder / "rows.json").read_bytes())
    sys.stdout.write("\n".join(report(answers, pages)) + "\n")


if __name__ == "__main__":
    main()

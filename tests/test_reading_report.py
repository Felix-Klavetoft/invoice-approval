import asyncio
import getpass
import json
import os
import platform
import re
import shutil
import signal
import sys
import threading
from pathlib import Path
from typing import Any, NamedTuple
lazy from collections.abc import Callable, Mapping

import pytest

from invoice_approval.reading.reader import NotFinishedError, WhyNotRead
from invoice_approval.sample_invoices.answers import SampleAnswers
from invoice_approval.sample_invoices.folder import write_sample_set
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS
from invoice_approval.sample_invoices.reading_report import (
    __main__ as report_program,
)
from invoice_approval.sample_invoices.reading_report.__main__ import main
from invoice_approval.sample_invoices.sample_set import make_sample_set
from simulated_foundry.contents import read_folder
from simulated_foundry.mistakes import Mistake, MistakeKind
from simulated_foundry.service import KEY as FOUNDRY_KEY
from simulated_foundry.service import Behavior, make_service
from tests.foundry_stand_in import serve
from tests.gateway_stand_in import (
    KEY,
    Reply,
    Request,
    completion,
    gateway_stand_in,
    refusal,
    right_part,
)

type Answer = dict[str, Any]
type Change = Callable[[str, Answer], Reply]


class Outcome(NamedTuple):
    exit_code: object
    report: str
    files_asked_about: list[str]


@pytest.fixture
def samples(tmp_path: Path) -> Path:
    folder = tmp_path / "samples"
    write_sample_set(make_sample_set(1, 6, DEVELOPMENT_LAYOUTS), folder)
    return folder


def answer_right(_: str, answer: Answer) -> Reply:
    return completion(json.dumps(answer))


def write_report(
    samples: Path,
    change: Change = answer_right,
    *options: str,
    environment: Mapping[str, str] | None = None,
) -> Outcome:
    by_number = {
        sample.answers.invoice.invoice_number.text: sample.answers
        for sample in make_sample_set(1, 6, DEVELOPMENT_LAYOUTS).samples
        if isinstance(sample.answers, SampleAnswers)
    }
    asked: list[str] = []

    def reply(request: Request) -> Reply:
        words = request.numbered_text.split()
        asked.extend(word for word in words if word in by_number)
        shown = by_number[asked[-1]]
        return change(shown.file, right_part(shown.invoice, request))

    report = samples.parent / "report.md"
    exit_code: object = 0
    with gateway_stand_in(reply) as stand_in, pytest.MonkeyPatch.context() as patch:
        patch.setenv("READING_GATEWAY_URL", stand_in.url)
        patch.setenv("READING_GATEWAY_KEY", KEY)
        for name, value in (environment or {}).items():
            patch.setenv(name, value)
        try:
            main([str(samples), str(report), *options])
        except SystemExit as stopped:
            exit_code = stopped.code
    return Outcome(
        exit_code,
        report.read_text(encoding="utf-8") if report.exists() else "",
        [by_number[number].file for number in asked],
    )


def change_answers(samples: Path, file: str, change: Callable[[Answer], None]) -> None:
    path = samples / "answers" / file
    answers = json.loads(path.read_text(encoding="utf-8"))
    change(answers)
    path.write_text(json.dumps(answers), encoding="utf-8")


def rows_of(report: str, heading: str) -> list[list[str]]:
    [_, section] = report.split(f"# {heading}\n")
    lines = section.partition("\n## ")[0].splitlines()
    table = [line for line in lines if line.startswith("|")]
    return [[cell.strip() for cell in line.split("|")[1:-1]] for line in table[2:]]


NONE = "0 (0.0%)"
EXPECTED_VALUES = {
    ("supplier", "every layout"): ["6", "5 (83.3%)", NONE, NONE, "1 (16.7%)", ""],
    ("invoice number", "modern"): [
        "2",
        "1 (50.0%)",
        "1 (50.0%)",
        NONE,
        NONE,
        "not_answered 1",
    ],
    ("total", "classic"): ["2", "1 (50.0%)", NONE, "1 (50.0%)", NONE, ""],
    ("line quantity", "classic"): ["16", "14 (87.5%)", NONE, "2 (12.5%)", NONE, ""],
    ("line amount", "modern"): [
        "20",
        "19 (95.0%)",
        "1 (5.0%)",
        NONE,
        NONE,
        "not_answered 1",
    ],
    ("line amount", "typewriter"): ["11", "9 (81.8%)", NONE, NONE, "2 (18.2%)", ""],
    ("line amount", "every layout"): [
        "47",
        "43 (91.5%)",
        "1 (2.1%)",
        "1 (2.1%)",
        "2 (4.3%)",
        "not_answered 1",
    ],
}


def right_lines(file: str) -> list[list[str]]:
    [invoice] = [
        sample.answers.invoice
        for sample in make_sample_set(1, 6, DEVELOPMENT_LAYOUTS).samples
        if isinstance(sample.answers, SampleAnswers) and sample.answers.file == file
    ]
    return [
        [
            line.description.value,
            str(line.quantity.value),
            str(line.unit_price.value),
            str(line.amount.value),
        ]
        for line in invoice.lines
    ]


def test_the_report_counts_each_planted_mistake_where_it_was_planted(
    samples: Path,
) -> None:
    def plant_two_in_the_first(answers: Answer) -> None:
        answers["invoice"]["total"]["value"] = "1.00"
        answers["invoice"]["lines"][2]["quantity"]["value"] = 999

    def leave_out_the_last_line(answers: Answer) -> None:
        del answers["invoice"]["lines"][-1]

    change_answers(samples, "0001.json", plant_two_in_the_first)
    change_answers(samples, "0004.json", leave_out_the_last_line)

    def change(file: str, answer: Answer) -> Reply:
        if file == "0002.pdf":
            answer["invoice_number"] = None
        if file == "0003.pdf":
            return completion(json.dumps(answer), "length")
        if file == "0005.pdf" and "supplier" not in answer:
            answer["items"] = [item for item in answer["items"] if item["row"] != 13]
        return completion(json.dumps(answer))

    outcome = write_report(samples, change)

    assert outcome.exit_code == 0
    assert rows_of(outcome.report, "Invoices") == [
        ["classic", "2", "0 (0.0%)", "0 (0.0%)", "2 (100.0%)", "0 (0.0%)"],
        ["modern", "2", "0 (0.0%)", "2 (100.0%)", "0 (0.0%)", "0 (0.0%)"],
        ["typewriter", "2", "1 (50.0%)", "0 (0.0%)", "0 (0.0%)", "1 (50.0%)"],
        ["every layout", "6", "1 (16.7%)", "2 (33.3%)", "2 (33.3%)", "1 (16.7%)"],
    ]
    last_line = right_lines("0004.pdf")[-1]
    assert rows_of(outcome.report, "Wrong values") == [
        ["0001.pdf", "total", "6036.41", "1.00"],
        ["0001.pdf", "line quantity", right_lines("0001.pdf")[2][1], "999"],
        ["0004.pdf", "line description", last_line[0], "no such line"],
        ["0004.pdf", "line quantity", last_line[1], "no such line"],
        ["0004.pdf", "line unit price", last_line[2], "no such line"],
        ["0004.pdf", "line amount", last_line[3], "no such line"],
    ]
    values = {
        (field, layout): counts
        for field, layout, *counts in rows_of(outcome.report, "Values")
    }
    assert len(values) == 11 * 4
    assert {key: values[key] for key in EXPECTED_VALUES} == EXPECTED_VALUES
    assert rows_of(outcome.report, "Invoices that were not read") == [
        ["0003.pdf", "typewriter", WhyNotRead.ANSWER_CUT_OFF.message],
    ]
    assert [
        (file, lines, result)
        for file, _, lines, _, result in rows_of(outcome.report, "Time")
    ] == [
        ("0001.pdf", "7", "2 wrong"),
        ("0002.pdf", "2", "1 missing"),
        ("0003.pdf", "2", "not read"),
        ("0004.pdf", "8", "4 wrong, an extra line"),
        ("0005.pdf", "18", "4 missing"),
        ("0006.pdf", "9", "every value right"),
    ]


def test_the_report_shows_how_often_each_level_is_right_and_what_goes_through(
    samples: Path,
) -> None:
    def change_the_right_date(answers: Answer) -> None:
        answers["invoice"]["date"]["value"] = "2001-01-01"

    change_answers(samples, "0004.json", change_the_right_date)

    def change(file: str, answer: Answer) -> Reply:
        if file == "0002.pdf":
            answer["invoice_number"]["text"] = "X-1"
            answer["total"] = None
        return completion(json.dumps(answer))

    report = write_report(samples, change).report

    levels = {
        (level, layout): counts
        for level, layout, *counts in rows_of(report, "Confidence")
    }
    assert levels["high", "classic"] == ["54", "54 (100.0%)", NONE, "up to 5.4%"]
    assert levels["medium", "classic"] == ["24", "23 (95.8%)", "1 (4.2%)", ""]
    assert levels["low", "every layout"] == ["0", "", "", ""]
    assert levels["turned down", "modern"] == ["3", "2 (66.7%)", "1 (33.3%)", ""]
    fields = {
        (field, level): counts
        for field, level, *counts in rows_of(report, "The levels of each field")
    }
    assert fields["date", "medium"] == ["6", "5 (83.3%)", "1 (16.7%)", ""]
    assert fields["total", "high"] == ["5", "5 (100.0%)", NONE, "up to 45.1%"]
    assert ["0002.pdf", "invoice number", "X-1", "WE26-3002"] in rows_of(
        report,
        "What was turned down",
    )
    [_, decisions] = report.split("\n## Without a person\n")
    assert rows_of(decisions, "Why the others go to a person") == [
        ["`total_too_large`", "3", "3"],
        ["`unknown_text`", "1", "0"],
        *[
            [f"`{name}_missing`", "1", "0"]
            for name in ("invoice_number", "currency", "tax", "total")
        ],
    ]
    for row in (
        "| classic | 2 | 1 (50.0%) | 1 |  |",
        "| typewriter | 2 | 1 (50.0%) | 0 | up to 95.0% |",
        "| every layout | 6 | 2 (33.3%) | 1 |  |",
    ):
        assert row in decisions


def test_a_part_of_a_turned_down_value_counts_with_or_without_spaces_at_the_pipe(
    samples: Path,
) -> None:
    copied = {
        "0001.pdf": "VAT 10%|{amount}",
        "0002.pdf": "VAT 10% |{amount}",
        "0003.pdf": "VAT 10%|0.01",
    }

    def change(file: str, answer: Answer) -> Reply:
        if file in copied and "taxes" in answer:
            [tax] = answer["taxes"]
            amount = tax["text"].rpartition(" | ")[2]
            tax["text"] = copied[file].format(amount=amount)
            answer["total"] = None
        return completion(json.dumps(answer))

    report = write_report(samples, change).report

    levels = rows_of(report, "The levels of each field")
    assert ["tax", "turned down", "3", "2 (66.7%)", "1 (33.3%)", ""] in levels


def test_a_line_that_the_page_reader_overlooks_counts_as_missing(
    samples: Path,
) -> None:
    def add_a_line(answers: Answer) -> None:
        lines = answers["invoice"]["lines"]
        added = json.loads(json.dumps(lines[0]))
        for cell in added.values():
            cell["place"] |= {"bottom": 2.0, "top": 12.0}
        lines.insert(0, added)

    change_answers(samples, "0002.json", add_a_line)

    report = write_report(samples).report

    counts = ["21", "20 (95.2%)", "1 (4.8%)", NONE, NONE, "no line 1"]
    assert ["line amount", "modern", *counts] in rows_of(report, "Values")
    assert rows_of(report, "Wrong values") == []


def test_a_line_that_the_answers_lack_and_the_model_leaves_out_is_not_missing(
    samples: Path,
) -> None:
    [*_, last] = right_lines("0002.pdf")

    def leave_out_the_last_line(answers: Answer) -> None:
        del answers["invoice"]["lines"][-1]

    def change(file: str, answer: Answer) -> Reply:
        if file == "0002.pdf":
            answer["items"] = [
                item for item in answer["items"] if item["description"] != last[0]
            ]
        return completion(json.dumps(answer))

    change_answers(samples, "0002.json", leave_out_the_last_line)

    report = write_report(samples, change).report

    assert rows_of(report, "Invoices")[-1] == [
        "every layout",
        "6",
        "6 (100.0%)",
        *[NONE] * 3,
    ]
    results = {file: result for file, _, _, _, result in rows_of(report, "Time")}
    assert results["0002.pdf"] == "every value right, an extra line"


@pytest.mark.parametrize("folder", ["/Users/somebody/models", "models/somebody"])
def test_the_report_names_the_run_and_nothing_private(
    folder: str,
    samples: Path,
) -> None:
    environment = {"READING_GATEWAY_MODEL": f"{folder}/made-up-4bit"}
    write_report(samples, lambda _, __: refusal(503, "full"), environment=environment)
    progress = (samples.parent / "report.md.progress").read_text(encoding="utf-8")

    outcome = write_report(samples, environment=environment)

    about = dict(rows_of(outcome.report, "Reading report"))
    assert about["Reader"] == "local, which asks the gateway for made-up-4bit"
    assert "<samples> <report> --reader local`" in about["Command"]
    assert f"Python {platform.python_version()}" in about["Versions"]
    assert "GB of memory" in about["Computer"] or sys.platform == "win32"
    assert about["Started"].endswith("UTC")
    assert "held-back" not in outcome.report
    private = (
        KEY,
        "somebody",
        "127.0.0.1",
        str(samples),
        str(Path.home()),
        getpass.getuser(),
        platform.node(),
    )
    for text in private:
        assert text not in outcome.report
        assert text not in progress


def test_a_stopped_run_goes_on_with_the_invoices_that_are_left(samples: Path) -> None:
    def fail_at_the_third(file: str, answer: Answer) -> Reply:
        is_down = file == "0003.pdf"
        return refusal(503, "full") if is_down else answer_right(file, answer)

    stopped = write_report(samples, fail_at_the_third)

    assert "Stopped at 0003.pdf" in str(stopped.exit_code)
    assert not stopped.report
    progress = samples.parent / "report.md.progress"
    with progress.open("ab") as file:
        file.write(b'{"file": "0003.pdf", "sec')

    finished = write_report(samples)

    assert finished.exit_code == 0
    assert finished.files_asked_about == [f"000{number}.pdf" for number in range(3, 7)]
    assert "| every layout | 6 | 6 (100.0%) |" in finished.report
    assert not progress.exists()

    again = write_report(samples)

    assert again.exit_code == 2
    assert again.report == finished.report
    assert not again.files_asked_about


def test_a_second_run_of_the_same_report_stops_and_leaves_the_first_alone(
    samples: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seconds: list[Outcome] = []

    def start_another_run(file: str, answer: Answer) -> Reply:
        if file in {"0001.pdf", "0004.pdf"}:
            seconds.append(write_report(samples))
        is_down = file == "0004.pdf"
        return refusal(503, "full") if is_down else answer_right(file, answer)

    stopped = write_report(samples, start_another_run)
    shown = capsys.readouterr().err
    finished = write_report(samples)

    assert "Stopped at 0004.pdf" in str(stopped.exit_code)
    assert seconds == [Outcome(2, "", [])] * 2
    progress = samples.parent / "report.md.progress"
    message = (
        f"another run uses {progress}. Run the command again when that run has ended,"
        " or give the report another name"
    )
    assert shown.count(message) == len(seconds)
    assert finished.exit_code == 0
    assert finished.files_asked_about == ["0004.pdf", "0005.pdf", "0006.pdf"]
    assert "| every layout | 6 | 6 (100.0%) |" in finished.report


def test_a_run_that_waited_while_another_wrote_the_report_reads_nothing(
    samples: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    others: list[Outcome] = []

    def find_computer_after_another_run() -> str:
        monkeypatch.undo()
        others.append(write_report(samples))
        return "this computer"

    monkeypatch.setattr(
        report_program,
        "describe_computer",
        find_computer_after_another_run,
    )

    late = write_report(samples)

    [other] = others
    assert other.exit_code == 0
    assert late == Outcome(2, other.report, [])
    assert "report.md already exists" in capsys.readouterr().err
    assert {path.name for path in samples.parent.iterdir()} == {"report.md", "samples"}


def test_a_report_leaves_every_other_file_in_its_folder_as_it_was(
    samples: Path,
) -> None:
    other_report = samples.parent / "report.md.new"
    other_report.write_text("Another finished report", encoding="utf-8")

    written = write_report(samples)

    assert written.exit_code == 0
    assert "| every layout | 6 | 6 (100.0%) |" in written.report
    assert other_report.read_text(encoding="utf-8") == "Another finished report"
    assert {path.name for path in samples.parent.iterdir()} == {
        "report.md",
        "report.md.new",
        "samples",
    }


def test_a_report_that_another_run_wrote_in_the_meantime_is_left_as_it_is(
    samples: Path,
) -> None:
    report = samples.parent / "report.md"

    def finish_another_run(file: str, answer: Answer) -> Reply:
        if file == "0006.pdf":
            report.write_text("The report of another run", encoding="utf-8")
        return answer_right(file, answer)

    slower = write_report(samples, finish_another_run)

    assert slower.report == "The report of another run"
    [own] = samples.parent.glob("*.new")
    assert "| every layout | 6 | 6 (100.0%) |" in own.read_text(encoding="utf-8")
    assert slower.exit_code == (
        f"{report} was made by another run in the meantime, and is left as it is."
        f" The report of this run is {own}"
    )
    assert {path.name for path in samples.parent.iterdir()} == {
        "report.md",
        own.name,
        "samples",
    }


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no pthread_kill")
def test_ctrl_c_stops_at_once_and_keeps_what_was_read(
    samples: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert sys.platform != "win32"
    waiting = threading.get_ident()
    handler = signal.signal(signal.SIGINT, signal.default_int_handler)

    def press_ctrl_c_at_the_second(file: str, answer: Answer) -> Reply:
        if file == "0002.pdf":
            signal.pthread_kill(waiting, signal.SIGINT)
            return Reply(200, "", is_never_sent=True)
        return answer_right(file, answer)

    stopped = write_report(samples, press_ctrl_c_at_the_second)
    signal.signal(signal.SIGINT, handler)

    assert stopped.exit_code == 130
    assert "Stopped." in capsys.readouterr().err
    assert write_report(samples).files_asked_about == [
        f"000{number}.pdf" for number in range(2, 7)
    ]


@pytest.mark.parametrize("changed", ["model", "folder of the model", "invoices"])
def test_a_run_does_not_go_on_from_another_run(
    changed: str,
    samples: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = {"READING_GATEWAY_MODEL": "/models/v1/made-up"}
    write_report(samples, lambda _, __: refusal(503, "full"), environment=before)
    models = {"model": "/models/v1/other", "folder of the model": "/models/v2/made-up"}
    environment = {
        "READING_GATEWAY_MODEL": models.get(changed, before["READING_GATEWAY_MODEL"]),
    }
    if changed == "invoices":
        (samples / "suppliers.json").write_text("[]", encoding="utf-8")

    outcome = write_report(samples, environment=environment)

    assert outcome.exit_code == 2
    assert "belongs to a run with other" in capsys.readouterr().err
    assert not outcome.files_asked_about


async def run_report(samples: Path, report: Path, settings: dict[str, str]) -> int:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "invoice_approval.sample_invoices.reading_report",
        samples,
        report,
        env=os.environ | settings,
    )
    return await process.wait()


def test_a_run_does_not_go_on_with_other_code(samples: Path, tmp_path: Path) -> None:
    source = tmp_path / "src"
    shutil.copytree(
        Path(__file__).parents[1] / "src",
        source,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    code = source / "invoice_approval" / "reading" / "long_invoice.py"
    report = tmp_path / "report.md"

    with gateway_stand_in(lambda _: refusal(503, "full")) as stand_in:
        exit_codes: list[int] = []
        for limit in (15, 50):
            text = code.read_text(encoding="utf-8")
            changed = re.sub(r"(?m)^MOST_LINES = \d+", f"MOST_LINES = {limit}", text)
            code.write_text(changed, encoding="utf-8")
            settings = {
                "PYTHONPATH": str(source),
                "READING_GATEWAY_URL": stand_in.url,
                "READING_GATEWAY_KEY": KEY,
            }
            exit_codes.append(asyncio.run(run_report(samples, report, settings)))

    assert exit_codes == [1, 2]
    assert len(stand_in.requests) == 1


def test_an_invoice_that_takes_too_long_counts_as_not_read(samples: Path) -> None:
    outcome = write_report(samples, lambda _, __: refusal(504, "timeout"))

    assert outcome.exit_code == 0
    assert len(rows_of(outcome.report, "Invoices that were not read")) == 6


def test_held_back_invoices_need_the_option_and_the_report_says_so(
    samples: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    allowed = write_report(samples, answer_right, "--held-back")
    assert allowed.exit_code == 2
    for number in range(1, 7):
        change_answers(
            samples,
            f"000{number}.json",
            lambda answers: answers.update(layout="margin"),
        )

    refused = write_report(samples)

    assert refused.exit_code == 2
    assert not refused.files_asked_about
    assert "Add --held-back" in capsys.readouterr().err
    report = write_report(samples, answer_right, "--held-back").report
    assert "These are the held-back invoices." in report
    assert "--reader local --held-back`" in report


def test_the_other_reader_gets_the_same_kind_of_report(
    samples: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mistake = Mistake("0002.pdf", "InvoiceId", MistakeKind.MISSING_VALUE)
    behavior = Behavior(running_polls=0)
    with serve(make_service(read_folder(samples, [mistake]), behavior)) as url:
        monkeypatch.setenv("READING_FOUNDRY_ENDPOINT", url)
        monkeypatch.setenv("READING_FOUNDRY_KEY", FOUNDRY_KEY)
        main([str(samples), str(tmp_path / "foundry.md"), "--reader", "foundry"])

    report = (tmp_path / "foundry.md").read_text(encoding="utf-8")
    assert "at a service on this computer, not Azure" in report
    assert "| every layout | 6 | 5 (83.3%) | 1 (16.7%) | 0 (0.0%) |" in report


def test_a_file_whose_check_does_not_finish_stops_the_report_and_keeps_what_was_read(
    samples: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def take_too_long(_pdf: bytes) -> None:
        raise NotFinishedError(WhyNotRead.TOO_SLOW_TO_OPEN)

    with monkeypatch.context() as patch:
        patch.setattr(report_program, "check_document", take_too_long)
        stopped = write_report(samples)
    finished = write_report(samples)

    assert stopped.exit_code == (
        "0001.pdf was not checked. It took too long to take the text from the PDF. "
        "What was read is saved. Run the same command again to go on."
    )
    assert not stopped.report
    assert finished.exit_code == 0
    assert not finished.files_asked_about

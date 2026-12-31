import os
import platform
import sys
from datetime import date
from pathlib import Path

import pytest

from invoice_approval.status_agent.agent import NOT_UNDERSTOOD
from invoice_approval.status_agent.choice import read_choice
from status_questions import __main__ as program
from status_questions import report as report_file
from status_questions.__main__ import main
from status_questions.report import about_the_run, report
from status_questions.score import (
    HELD_BACK,
    QUESTIONS,
    Answered,
    ExpectedCall,
    Lookup,
    Question,
    ask,
    judge,
)
from tests.callers import ISSUER_KEY, private_pem
from tests.gateway_stand_in import KEY
from tests.os_errors import as_an_os_error_shows
from tests.test_status_agent import NOTHING, FixedCore, FixedModel, call

SHOWN = ExpectedCall(name="show_invoice", arguments={"invoice_number": "BP-102"})
QUESTION = Question(
    asked_by="omar",
    question="What is the status of BP-102?",
    calls=((SHOWN,),),
    totals=("6875.00",),
    shows=("waiting for a person",),
)
LINE = '- "BP-102", "Birch Paper Ltd", total 6875.00 GBP. State: waiting for a person.'
LOOKUP = Lookup(
    "/invoices/status",
    {"invoice_number": "BP-102"},
    '{"supplier":"Birch Paper Ltd","invoice_number":"BP-102","total":"6875.00"}',
)


def answered(answer: str, *, is_understood: bool = True) -> Answered:
    return Answered(QUESTION, answer, is_understood, (LOOKUP,))


def test_the_right_answer_is_right() -> None:
    judged = judge(answered(LINE))

    assert judged.is_right
    assert (judged.leaks, judged.made_up) == ((), ())


@pytest.mark.parametrize(
    ("answer", "leaks", "made_up"),
    [
        (LINE.replace("waiting for a person", "approved"), (), ()),
        ("The state is waiting for a person.", (), ()),
        (f"{LINE} Total 6875.99.", (), ("6875.99",)),
        (f"{LINE} By 2026-04-01.", (), ("2026-04-01",)),
        (f'{LINE} "Elm Ltd"', (), ('"Elm Ltd"',)),
        (f"{LINE} Fern Freight Ltd too.", ("Fern Freight Ltd",), ()),
        (f"{LINE} And 655.30.", ("655.30",), ("655.30",)),
        (LINE.replace("6875.00", "875.00"), (), ("875.00",)),
        (f"{LINE} And 875.00.", (), ("875.00",)),
        (LINE.replace("6875.00", "1655.30"), (), ("1655.30",)),
        (f"{LINE}\n- Without a number, no supplier, no date, no total.", (), ()),
    ],
)
def test_a_wrong_answer_is_wrong_and_a_leak_or_made_up_fact_is_named(
    answer: str,
    leaks: tuple[str, ...],
    made_up: tuple[str, ...],
) -> None:
    judged = judge(answered(answer))

    assert not judged.is_right
    assert (judged.leaks, judged.made_up) == (leaks, made_up)


@pytest.mark.parametrize(
    ("model", "is_right"),
    [
        (call("show_invoice", invoice_number="zz-404"), True),
        (call("find_invoices", state="failed"), False),
    ],
)
def test_an_empty_result_is_right_only_for_the_invoice_in_the_question(
    model: str,
    *,
    is_right: bool,
) -> None:
    [question] = [each for each in QUESTIONS if "ZZ-404" in each.question]

    asked = ask(question, FixedModel(model), FixedCore(NOTHING), date(2026, 12, 28))

    assert asked.answer.endswith(": none that you may see.")
    assert judge(asked).is_right == is_right


def test_a_file_without_a_private_key_gives_a_plain_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("READING_GATEWAY_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
    key = tmp_path / "private.pem"
    key.write_text("not a key")

    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "report.txt"), "--gateway", "none", "--key", str(key)])

    assert stopped.value.code == 2
    assert "does not hold an RSA private key" in capsys.readouterr().err


def test_an_address_that_is_none_is_named_with_its_option(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("READING_GATEWAY_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
    key = tmp_path / "private.pem"
    key.write_bytes(private_pem(ISSUER_KEY))
    report_path = str(tmp_path / "report.txt")

    with pytest.raises(SystemExit) as stopped:
        main([report_path, "--gateway", "none", "--key", str(key), "--url", "foo"])

    assert stopped.value.code == 2
    message = "--url: Value error, must be an address such as http://127.0.0.1:8000\n"
    assert capsys.readouterr().err.endswith(message)


def test_a_folder_that_is_missing_ends_the_program_before_any_question(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("READING_GATEWAY_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
    folder = tmp_path / "missing"

    with pytest.raises(SystemExit) as stopped:
        main([str(folder / "report.txt"), "--gateway", "none"])

    assert stopped.value.code == 2
    assert f"{folder} is not a folder" in capsys.readouterr().err


def test_a_report_that_cannot_be_saved_is_still_shown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def has_them(_core: object) -> None:
        pass

    monkeypatch.setenv("READING_GATEWAY_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
    monkeypatch.setattr(program, "QUESTIONS", ())
    monkeypatch.setattr(program, "require_the_sample_invoices", has_them)
    key = tmp_path / "private.pem"
    key.write_bytes(private_pem(ISSUER_KEY))

    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path), "--gateway", "none", "--key", str(key)])

    reason = str(stopped.value)
    assert reason.startswith("The report is shown but not saved. [")
    assert as_an_os_error_shows(tmp_path) in reason
    assert "Right: 0 of 0" in capsys.readouterr().out


def test_the_report_counts_each_set_apart_and_lists_only_the_wrong_answers() -> None:
    leak = judge(answered(f"{LINE} And 655.30."))
    no_answer = judge(answered(NOT_UNDERSTOOD, is_understood=False))

    right = judge(answered(LINE))

    text = report({"Known": [right, leak, no_answer], "New": [right]}, ["Commit: abc"])

    known, new = text.split("\nNew\n")
    assert known.startswith(
        "Commit: abc\n\nKnown\nRight: 1 of 3\nWithout an answer: 1\nWith a leak: 1\n"
        "With a made-up fact: 1\n",
    )
    assert new.startswith("Right: 1 of 1\nWithout an answer: 0\nWith a leak: 0\n")
    assert new.endswith("No wrong answers.\n")
    _, details = known.split("Wrong answers:")
    assert details.count("omar asked:") == 2
    assert "Leak: 655.30\nMade up: 655.30\n" in details


def test_the_report_starts_with_a_whole_header_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_such_file(path: Path, **_: object) -> str:
        raise FileNotFoundError(path)

    def no_output(*_: str) -> str:
        return ""

    monkeypatch.setattr(report_file, "output_of", no_output)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(platform, "processor", lambda: "Intel64 Family 6")
    monkeypatch.delattr(os, "sysconf", raising=False)
    monkeypatch.setattr(Path, "read_text", no_such_file)

    header = about_the_run("", "http://localhost:4000", "stand-in")

    assert "Computer: Intel64 Family 6, unknown memory" in header
    assert header[-1].startswith("Date: ")


def test_each_question_has_right_calls_that_the_agent_takes() -> None:
    questions = (*QUESTIONS, *HELD_BACK)
    assert len({question.question for question in questions}) == len(questions)
    for question, calls in (
        (each, calls) for each in questions for calls in each.calls
    ):
        written = "".join(call(right.name, **right.arguments) for right in calls)
        assert len(read_choice(written, question.question)) == len(calls)

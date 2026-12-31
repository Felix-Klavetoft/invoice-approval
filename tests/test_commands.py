import asyncio
import os
import subprocess
import sys
from pathlib import Path
lazy from collections.abc import Callable, Sequence

import pytest

from invoice_approval import export, local_issuer, sample_email
from invoice_approval.approval_page.__main__ import main as show_page
from invoice_approval.processing.__main__ import main as process
from tests.gateway_stand_in import KEY

NO_DATABASE = (
    "The database does not answer. Start it, name its settings as in"
    " uv run --env-file .env, and run the program again."
)


@pytest.mark.parametrize(
    ("files", "message"),
    [
        (["there.eml", "invoice.pdf"], "there.eml already exists. Hand it in first"),
        (["new.eml", "none.pdf"], "No such file or directory: 'none.pdf'"),
    ],
)
def test_a_sample_email_that_cannot_be_written_gives_a_plain_message(
    files: list[str],
    message: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "there.eml").write_text("an earlier e-mail")
    (tmp_path / "invoice.pdf").write_bytes(b"%PDF-1.7")

    with pytest.raises(SystemExit) as stopped:
        sample_email.main(files)

    assert stopped.value.code == 2
    assert message in capsys.readouterr().err
    assert (tmp_path / "there.eml").read_text() == "an earlier e-mail"
    assert not (tmp_path / "new.eml").exists()


def test_ctrl_c_ends_the_export_with_a_plain_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def press_ctrl_c(_folder: Path) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(export, "export_next", press_ctrl_c)

    with pytest.raises(SystemExit) as stopped:
        export.main([str(tmp_path)])

    assert stopped.value.code == 130
    assert capsys.readouterr().err == "Stopped. Run the same command again to go on.\n"


@pytest.mark.parametrize(
    ("program", "options"),
    [(export.main, ["."]), (process, ["--own-name", "Halvermere Workshops Ltd"])],
    ids=["export", "processing"],
)
def test_a_database_that_does_not_answer_is_named_with_what_to_do(
    program: Callable[[Sequence[str]], None],
    options: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("READING_GATEWAY_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "1")

    with pytest.raises(SystemExit) as stopped:
        program(options)

    assert str(stopped.value.code).startswith(NO_DATABASE)


@pytest.mark.parametrize(
    ("program", "options"),
    [(local_issuer.main, ["vera"]), (show_page, [])],
    ids=["local issuer", "approval page"],
)
def test_a_key_file_that_cannot_be_read_is_named(
    program: Callable[[Sequence[str]], None],
    options: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(path: Path) -> bytes:
        raise PermissionError(13, "Permission denied", path.name)

    key = tmp_path / "private.pem"
    key.write_text("a key")
    monkeypatch.setattr(Path, "read_bytes", refuse)

    with pytest.raises(SystemExit) as stopped:
        program([*options, "--key", str(key)])

    assert stopped.value.code == 2
    assert "Permission denied: 'private.pem'" in capsys.readouterr().err


@pytest.mark.parametrize("program", ["processing", "approval_page"])
def test_ctrl_c_while_a_program_loads_ends_it_with_a_plain_message(
    program: str,
    tmp_path: Path,
) -> None:
    for library in ("psycopg", "uvicorn"):
        (tmp_path / f"{library}.py").write_text("raise KeyboardInterrupt")

    async def finish() -> tuple[int | None, bytes]:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            f"invoice_approval.{program}",
            env=os.environ | {"PYTHONPATH": str(tmp_path)},
            stderr=subprocess.PIPE,
        )
        _, errors = await process.communicate()
        return process.returncode, errors

    code, errors = asyncio.run(finish())

    assert [code, errors.split()] == [130, [b"Stopped."]]


PROCESS_WITHOUT_END = """
from itertools import count
from uuid import UUID
from invoice_approval.processing import __main__ as program
from invoice_approval.processing.step import Outcome

numbers = count()
program.process_next = lambda *_: Outcome(UUID(int=next(numbers)), "approved")
program.require_upgraded = lambda *_: None
program.main(["--own-name", "Halvermere Workshops Ltd"])
"""


@pytest.mark.skipif(sys.platform == "win32", reason="needs a shell")
def test_the_processing_stops_when_nothing_reads_its_output() -> None:
    answer = subprocess.run(
        [
            "/bin/bash",
            "-c",
            '"$PYTHON" -c "$PROGRAM" | head -n 1; exit ${PIPESTATUS[0]}',
        ],
        env=os.environ
        | {
            "PYTHON": sys.executable,
            "PROGRAM": PROCESS_WITHOUT_END,
            "READING_GATEWAY_URL": "http://127.0.0.1:1",
            "READING_GATEWAY_KEY": KEY,
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert answer.stdout == "00000000-0000-0000-0000-000000000000: approved\n"
    assert answer.stderr == "Stopped. Nothing reads the output any more.\n"
    assert answer.returncode == 1

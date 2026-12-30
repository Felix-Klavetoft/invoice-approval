lazy from collections.abc import Callable, Sequence
lazy from pathlib import Path

import pytest

from invoice_approval import export, sample_email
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

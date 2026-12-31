import re
import socket
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from pathlib import Path
from shutil import copyfile
from threading import Barrier

import pytest
lazy import psycopg

from integration.test_emails import pdf, rows_in_history
from invoice_approval import inbox, sample_email

INVOICE = re.compile(r"  (\S+): invoice (\S+), received\n")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "inbox"


def write_email(path: Path, *contents: str) -> None:
    files = [path.parent.parent / f"{content}.pdf" for content in contents]
    for file, content in zip(files, contents, strict=True):
        file.write_bytes(pdf(content))
    sample_email.main([str(path), *map(str, files)])


def run(folder: Path, port: int) -> None:
    inbox.main([str(folder), "--port", str(port)])


def names_in(folder: Path) -> list[str]:
    names = [path.name for path in folder.iterdir()]
    return sorted(re.sub(r"(?:-[0-9a-f]{16})+\.", ".", name) for name in names)


def test_each_email_in_the_folder_is_handed_in_and_moved(
    folder: Path,
    port: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_email(folder / "first.eml", "folder-1", "folder-2")
    copyfile(folder / "first.eml", folder / "first again.EML")
    write_email(folder / "second.eml", "folder-2")
    (folder / "notes.txt").write_text("notes")
    capsys.readouterr()

    run(folder, port)

    printed = capsys.readouterr().out
    found = INVOICE.findall(printed)
    ids = dict(found)
    assert len(set(ids.values())) == 2
    assert found == [
        (name, ids[name])
        for name in (
            "folder-1.pdf",
            "folder-2.pdf",
            "folder-1.pdf",
            "folder-2.pdf",
            "folder-2.pdf",
        )
    ]
    assert names_in(folder) == ["done", "notes.txt"]
    assert names_in(folder / "done") == ["first again.eml", "first.eml", "second.eml"]


def test_an_attached_email_and_a_file_without_a_name_are_listed(
    folder: Path,
    port: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    forwarded = EmailMessage()
    forwarded.set_content("Use the new reference.")
    outer = EmailMessage()
    outer["From"] = "billing@birch.example"
    outer.add_attachment(forwarded, filename="forwarded.eml")
    outer.add_attachment(pdf("no name"), maintype="application", subtype="pdf")
    folder.mkdir()
    (folder / "outer.eml").write_bytes(outer.as_bytes())

    run(folder, port)

    first, second, third = capsys.readouterr().out.splitlines()
    assert first == "outer.eml: handed in"
    assert second == "  forwarded.eml: not accepted. The file is not a PDF."
    assert third.startswith("  a file without a name: invoice ")


def test_the_invoice_in_an_attached_email_file_is_taken_in(
    folder: Path,
    port: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved = folder.parent / "saved" / "saved.eml"
    write_email(saved, "in-a-saved-file")
    sample_email.main([str(folder / "outer.eml"), str(saved)])
    capsys.readouterr()

    run(folder, port)

    first, second, third = capsys.readouterr().out.splitlines()
    assert first == "outer.eml: handed in"
    assert second == "  saved.eml: not accepted. The file is not a PDF."
    assert third.startswith("  in-a-saved-file.pdf: invoice ")


def test_a_run_stopped_between_saving_and_moving_can_be_run_again(
    folder: Path,
    port: int,
    monkeypatch: pytest.MonkeyPatch,
    admin: psycopg.Connection,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_email(folder / "stopped.eml", "stopped")

    def stop(_path: Path, _target: Path) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", stop)
        with pytest.raises(SystemExit) as stopped:
            run(folder, port)
    saved = rows_in_history(admin)
    left = names_in(folder)
    run(folder, port)

    printed = capsys.readouterr()
    assert stopped.value.code == 130
    assert printed.err == "Stopped. Run the same command again to go on.\n"
    assert left == ["done", "stopped.eml"]
    assert admin.execute(
        """
        SELECT count(*) FROM invoices JOIN documents ON documents.id = document_id
        WHERE content = %s
        """,
        [pdf("stopped")],
    ).fetchall() == [(1,)]
    shown_before_the_stop, shown_again = INVOICE.findall(printed.out)
    assert shown_before_the_stop == shown_again
    assert rows_in_history(admin) == saved
    assert names_in(folder) == ["done"]


def test_two_runs_at_once_hand_in_each_email_once(
    folder: Path,
    port: int,
    admin: psycopg.Connection,
) -> None:
    before = rows_in_history(admin)
    for number in range(10):
        write_email(folder / f"{number}.eml", f"two-runs-{number}")
    start = Barrier(2)

    def run_at_once(_: int) -> None:
        start.wait()
        run(folder, port)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run_at_once, range(2)))

    assert names_in(folder) == ["done"]
    assert len(names_in(folder / "done")) == 10
    assert rows_in_history(admin) - before == 10 * len(
        ["emails", "documents", "invoices", "attachments"],
    )


def test_a_file_that_is_refused_does_not_stop_the_others(
    folder: Path,
    port: int,
) -> None:
    write_email(folder / "a whole.eml", "whole")
    whole = (folder / "a whole.eml").read_bytes()
    (folder / "b cut off.eml").write_bytes(whole[:-60])
    changed = whole.replace(b"Subject: Invoices", b"Subject: Changed")
    (folder / "c changed.eml").write_bytes(changed)
    with (folder / "d huge.eml").open("wb") as file:
        file.truncate(50_000_001)
    write_email(folder / "e many.eml", *(f"many-{n}" for n in range(51)))
    write_email(folder / "f last.eml", "last")

    run(folder, port)

    aside = folder / "not-accepted"
    reasons = [path.read_text() for path in sorted(aside.glob("*.txt"))]
    assert names_in(folder / "done") == ["a whole.eml", "f last.eml"]
    assert names_in(aside) == [
        "b cut off.eml",
        "b cut off.txt",
        "c changed.eml",
        "c changed.txt",
        "d huge.eml",
        "d huge.txt",
        "e many.eml",
        "e many.txt",
    ]
    for reason, part in zip(
        reasons,
        [
            "not a complete e-mail",
            "already saved",
            "larger than",
            "more than 50 attached files",
        ],
        strict=True,
    ):
        assert part in reason


@pytest.mark.parametrize("files", [1, 51])
def test_an_email_stays_in_the_folder_when_the_service_does_not_answer(
    files: int,
    folder: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_email(folder / "waiting.eml", *(f"waiting-{n}" for n in range(files)))

    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    with pytest.raises(SystemExit) as stop:
        run(folder, port)

    assert stop.value.code == 1
    assert names_in(folder) == ["waiting.eml"]
    assert capsys.readouterr().err == (
        "waiting.eml: left in the folder. No core service answers at"
        f" 127.0.0.1:{port}. Start it, or name its port with --port.\n"
    )

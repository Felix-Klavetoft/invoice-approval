import errno
import gc
import os
import sys
from contextlib import suppress
from email import message_from_bytes
from email.policy import default
from functools import partial
from itertools import count
lazy from collections.abc import Callable
lazy from pathlib import Path
lazy from types import FrameType

import pytest
lazy from _typeshed import TraceFunction

from invoice_approval import export, inbox, private_files, sample_email

ON_WINDOWS = sys.platform == "win32"
NO_RIGHTS = pytest.mark.skipif(
    ON_WINDOWS,
    reason="Windows has no such rights for a file",
)


def is_reached(
    step: int,
    program: Callable[[], object],
    event: Callable[[], object],
) -> bool:
    files = {module.__file__ for module in (inbox, private_files, sample_email)}
    left = step

    def trace(frame: FrameType, what: str, _: object) -> TraceFunction | None:
        nonlocal left
        if frame.f_code.co_filename not in files:
            return None
        left -= what == "line"
        if left == 0:
            sys.settrace(None)
            event()
        return trace

    sys.settrace(trace)
    try:
        with suppress(KeyboardInterrupt):
            program()
    finally:
        sys.settrace(None)
    return left <= 0


def files_attached_in(folder: Path) -> set[str | None]:
    return {
        part.get_filename()
        for path in folder.glob("*.eml")
        for part in message_from_bytes(
            path.read_bytes(),
            policy=default,
        ).iter_attachments()
    }


@pytest.mark.parametrize("is_stopped", [False, True], ids=["goes on", "is stopped"])
@pytest.mark.parametrize("is_moved", [False, True], ids=["in place", "moved"])
def test_a_sample_email_never_harms_one_that_is_saved_meanwhile(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    is_moved: bool,
    is_stopped: bool,
) -> None:
    for name in ("first.pdf", "second.pdf"):
        (tmp_path / name).write_bytes(b"%PDF-1.7")
    path = tmp_path
    saved: set[str] = set()

    def save(name: str) -> None:
        with suppress(SystemExit):
            sample_email.main([str(path), str(tmp_path / name)])
            saved.add(name)

    def meanwhile() -> None:
        if is_moved and path.exists():
            path.rename(path.with_name("moved.eml"))
        save("second.pdf")
        if is_stopped:
            raise KeyboardInterrupt

    for step in count(1):
        path = tmp_path / str(step) / "new.eml"
        saved.clear()
        if not is_reached(step, partial(save, "first.pdf"), meanwhile):
            assert step > 10
            break
        assert saved <= files_attached_in(path.parent), f"step {step}"
        others = {file.suffix for file in path.parent.iterdir()} - {".eml"}
        assert others <= ({".unfinished"} if is_stopped else set())
        refusal = capsys.readouterr().err
        if not is_stopped and "first.pdf" not in saved:
            taken_at_the_start = f" {path} already exists. Hand it in first, "
            is_taken_later = (
                f" [Errno {errno.EEXIST}] " in refusal
                and "hard links" not in refusal
                and refusal.endswith(f": {str(path)!r}\n")
            )
            assert taken_at_the_start in refusal or is_taken_later


@pytest.mark.parametrize("other_run", ["earlier", "meanwhile"])
def test_a_stopped_run_keeps_the_reason_from_another_run(
    other_run: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    folder = tmp_path

    def run() -> None:
        with suppress(SystemExit):
            inbox.main([str(folder)])

    def meanwhile() -> None:
        if other_run == "meanwhile":
            run()
        raise KeyboardInterrupt

    for step in count(1):
        folder = tmp_path / str(step)
        folder.mkdir()
        (folder / "new.eml").write_bytes(b"cut off")
        if other_run == "earlier":
            run()
            (folder / "new.eml").write_bytes(b"cut off")
        if not is_reached(step, run, meanwhile):
            assert step > 10
            break
        is_moved = list(folder.glob("not-accepted/*.txt")) != []
        if ON_WINDOWS and other_run == "meanwhile" and not is_moved:
            gc.collect()
            run()
        reasons = [path.read_text() for path in folder.glob("not-accepted/*.txt")]
        assert reasons
        for reason in reasons:
            assert reason.startswith("The file is not a complete e-mail. ")
        most_left = 1 if ON_WINDOWS else 0
        assert len(list(folder.rglob("*.unfinished"))) <= most_left


@NO_RIGHTS
def test_a_link_in_the_folder_leaves_the_rights_of_the_file_it_points_to(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    folder = tmp_path / "inbox"
    folder.mkdir()
    original = tmp_path / "original.eml"
    original.write_bytes(b"cut off")
    original.chmod(0o644)
    (folder / "new.eml").symlink_to(original)

    inbox.main([str(folder)])

    [moved] = folder.glob("not-accepted/*.eml")
    assert moved.readlink() == original
    assert original.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize(
    ("fault", "advice"),
    [
        (errno.EPERM, ". A new e-mail needs a disk with hard links"),
        (errno.ENAMETOOLONG, ""),
    ],
)
def test_a_sample_email_that_cannot_get_its_name_gives_a_plain_message(
    fault: int,
    advice: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(*_arguments: object, **_options: object) -> None:
        raise OSError(fault, "Refused")

    monkeypatch.setattr(os, "link", refuse)
    path = tmp_path / "new.eml"

    with pytest.raises(SystemExit) as stopped:
        sample_email.main([str(path)])

    assert stopped.value.code == 2
    assert f"Refused{advice}: {str(path)!r}" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limit")
def test_a_sample_email_that_does_not_fit_on_the_disk_leaves_no_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    resource = pytest.importorskip("resource")
    (tmp_path / "invoice.pdf").write_bytes(bytes(100_000))
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    files = [str(tmp_path / name) for name in ("new.eml", "invoice.pdf")]

    resource.setrlimit(resource.RLIMIT_FSIZE, (50_000, limits[1]))
    try:
        with pytest.raises(SystemExit) as stopped:
            sample_email.main(files)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)

    assert stopped.value.code == 2
    assert "File too large" in capsys.readouterr().err
    assert [path.name for path in tmp_path.iterdir()] == ["invoice.pdf"]


@NO_RIGHTS
def test_only_the_owner_can_read_an_exported_file_and_a_sample_email(
    tmp_path: Path,
) -> None:
    export.write_whole(tmp_path / "1.json", "{}")
    sample_email.main([str(tmp_path / "new.eml")])

    rights = {path.name: path.stat().st_mode & 0o777 for path in tmp_path.iterdir()}
    assert rights == {"1.json": 0o600, "new.eml": 0o600}

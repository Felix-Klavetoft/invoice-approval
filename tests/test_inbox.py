import asyncio
import itertools
import json
import os
import re
import sys
from base64 import b64decode, b64encode
from email import message_from_bytes, message_from_string
from email.message import EmailMessage
from email.policy import default
from hashlib import sha256
from pathlib import Path
from typing import IO, cast
from uuid import uuid4
lazy from collections.abc import AsyncIterator, Callable

import pytest
from starlette.requests import Request
from starlette.responses import StreamingResponse
lazy from starlette.types import Receive, Scope, Send

from invoice_approval import inbox
from invoice_approval.inbox import main, read_email, read_email_file
from invoice_approval.records import NotAcceptedError
from tests.foundry_stand_in import serve

PDF = b"%PDF-1.7 invoice"
INVOICE_ID = "018f0000-0000-7000-8000-000000000001"
IN_THE_TEXT = f"""\
From: Birch Paper <billing@birch.example>
Message-ID: <1@birch.example>
Subject: =?utf-8?q?R=C3=A4kning?= 17
Content-Type: multipart/alternative; boundary=outer

--outer
Content-Type: text/plain

The invoice is below.
--outer
Content-Type: multipart/mixed; boundary=inner

--inner
Content-Type: text/html

<p>The invoice is below.</p>
--inner
Content-Type: application/pdf
Content-Disposition: inline; filename="invoice.pdf"
Content-Transfer-Encoding: base64

{b64encode(PDF).decode()}
--inner--
--outer--
"""


def email_with(*files: tuple[str, bytes]) -> EmailMessage:
    message = EmailMessage()
    message["From"] = "billing@birch.example"
    message["Message-ID"] = "<2@birch.example>"
    message.set_content("The invoice is attached.")
    for name, content in files:
        message.add_attachment(
            content,
            maintype="application",
            subtype="pdf",
            filename=name,
        )
    return message


def files_in(content: bytes) -> list[tuple[str, bytes]]:
    email = json.loads(json.dumps(read_email(content, "digest")))
    return [
        (attachment["file_name"], b64decode(attachment["content"]))
        for attachment in email["attachments"]
    ]


def test_a_pdf_inside_the_text_of_an_email_is_found() -> None:
    email = read_email(IN_THE_TEXT.encode(), "digest")

    assert files_in(IN_THE_TEXT.encode()) == [("invoice.pdf", PDF)]
    assert email["message_id"] == "<1@birch.example>"
    assert email["sender"] == "Birch Paper <billing@birch.example>"
    assert email["subject"] == "Räkning 17"


def test_a_forwarded_email_is_found_and_so_is_the_pdf_in_it() -> None:
    outer = email_with(("first.pdf", PDF))
    outer.add_attachment(
        email_with(("second.pdf", PDF + b"2")),
        filename="forwarded.eml",
    )

    assert files_in(outer.as_bytes()) == [
        ("first.pdf", PDF),
        ("forwarded.eml", b""),
        ("second.pdf", PDF + b"2"),
    ]


def test_a_broken_email_file_does_not_stop_the_other_files() -> None:
    broken = email_with(("lost.pdf", PDF)).as_bytes()[:-10]
    outer = email_with(("broken.eml", broken), ("whole.pdf", PDF))

    assert files_in(outer.as_bytes()) == [("broken.eml", broken), ("whole.pdf", PDF)]


def test_a_part_with_an_unreadable_type_is_found() -> None:
    content = IN_THE_TEXT.replace(
        'application/pdf\nContent-Disposition: inline; filename="invoice.pdf"',
        "pdf",
    )

    assert files_in(content.encode()) == [("", PDF)]


def test_an_attached_text_file_is_found() -> None:
    message = email_with()
    message.add_attachment("notes", filename="notes.txt")

    assert files_in(message.as_bytes()) == [("notes.txt", b"notes\n")]


@pytest.mark.parametrize("line", ["", "Message-ID: <a b@birch.example>\n"])
def test_an_email_without_a_usable_id_gets_one_from_its_content(line: str) -> None:
    content = f"From: billing@birch.example\n{line}\nHello\n".encode()

    assert read_email(content, "digest")["message_id"] == "sha256:digest"


@pytest.mark.parametrize(
    "last_part_left",
    [
        "Message",
        "Message-ID: <1@birch.example>",
        "Content-Type: multi",
        "boundary=outer\n",
        "boundary=outer\n\n",
        "The invoice is below.",
        "filename=",
        "--inner--\n",
        "--outer-",
    ],
)
@pytest.mark.parametrize("line_end", ["\n", "\r\n"])
def test_a_file_that_is_cut_off_is_not_accepted(
    last_part_left: str,
    line_end: str,
) -> None:
    left = IN_THE_TEXT[: IN_THE_TEXT.index(last_part_left) + len(last_part_left)]
    content = left.replace("\n", line_end).encode()

    with pytest.raises(NotAcceptedError, match="Save the e-mail as a file once more"):
        read_email_file(content, "digest")


@pytest.mark.parametrize(
    "content",
    [
        b"",
        PDF,
        b"Subject: no sender\n\nHello\n",
        IN_THE_TEXT.encode()[:-40],
        IN_THE_TEXT.replace(b64encode(PDF).decode(), "JVB").encode(),
        IN_THE_TEXT.encode() * 2,
        IN_THE_TEXT.replace("--outer\n", "--other\n", 1).encode(),
    ],
    ids=[
        "empty",
        "a PDF",
        "no sender",
        "cut off",
        "broken base64",
        "two e-mails",
        "a part before the first boundary",
    ],
)
def test_a_file_that_is_not_a_complete_email_is_not_accepted(
    content: bytes,
) -> None:
    with pytest.raises(NotAcceptedError, match="Save the e-mail as a file once more"):
        read_email_file(content, "digest")


def with_a_long_type(kilobytes: int) -> bytes:
    long_type = "application/pdf " + "(a)" * (kilobytes * 1024 // 3)
    return IN_THE_TEXT.replace("application/pdf", long_type).encode()


def with_long_types_in_all(count: int) -> bytes:
    content = email_with(*((f"{number}.pdf", PDF) for number in range(count)))
    numbers = itertools.count()
    return re.sub(
        "application/pdf",
        lambda _found: f"application/pdf ({next(numbers)})" + "(a)" * 2400,
        content.as_string(),
    ).encode()


@pytest.mark.parametrize(
    "content",
    [
        IN_THE_TEXT.replace(" 17\n", " =?utf-8?q?17?=" * 600 + "\n").encode(),
        with_a_long_type(9),
        email_with(("forwarded.eml", with_a_long_type(9))).as_bytes(),
        with_long_types_in_all(40),
    ],
    ids=["subject", "part", "attached e-mail", "all together"],
)
def test_an_email_with_too_much_text_in_its_headers_is_not_accepted(
    content: bytes,
) -> None:
    with pytest.raises(NotAcceptedError, match="too much text in the headers"):
        read_email_file(content, "digest")


def with_parts_in_each_other(count: int) -> bytes:
    start = "".join(
        f"Content-Type: multipart/mixed; boundary=b{number}\n\n--b{number}\n"
        for number in range(count)
    )
    end = "".join(f"\n--b{number}--\n" for number in reversed(range(count)))
    return f"From: billing@birch.example\n{start}\nHello{end}".encode()


def forwarded(message: EmailMessage, times: int) -> EmailMessage:
    for number in range(times):
        outer = email_with((f"{number}.pdf", PDF))
        outer.add_attachment(message, filename=f"{number}.eml")
        message = outer
    return message


@pytest.mark.parametrize(
    "content",
    [
        with_parts_in_each_other(300),
        IN_THE_TEXT.replace("--outer\n", "--outer\n\n" * 1000, 1).encode(),
        email_with(("deep.eml", with_parts_in_each_other(300))).as_bytes(),
        forwarded(email_with(), 20).as_bytes(),
    ],
    ids=["in each other", "side by side", "attached e-mail", "e-mails in each other"],
)
def test_an_email_with_too_many_parts_is_not_accepted(
    content: bytes,
) -> None:
    with pytest.raises(NotAcceptedError, match="too many parts"):
        read_email_file(content, "digest")


def with_parts_side_by_side(count: int) -> bytes:
    parts = "--outer\n\nHello\n" * (count - 1)
    kind = "Content-Type: multipart/mixed; boundary=outer"
    return f"From: billing@birch.example\n{kind}\n\n{parts}--outer--\n".encode()


def forwarded_beside_a_text(content: bytes) -> bytes:
    outer = email_with()
    outer.add_attachment(message_from_bytes(content, EmailMessage, policy=default))
    return outer.as_bytes()


def forwarded_as_the_whole_body(content: bytes) -> bytes:
    outer = EmailMessage()
    outer["From"] = "billing@birch.example"
    outer.set_content(message_from_bytes(content, EmailMessage, policy=default))
    return outer.as_bytes()


def forwarded_as_the_only_attachment(content: bytes) -> bytes:
    outer = EmailMessage()
    outer["From"] = "billing@birch.example"
    outer.set_content(
        message_from_bytes(content, EmailMessage, policy=default),
        disposition="attachment",
        filename="forwarded.eml",
    )
    return outer.as_bytes()


@pytest.mark.parametrize(
    ("forward", "levels_added"),
    [
        (forwarded_beside_a_text, 2),
        (forwarded_as_the_whole_body, 1),
        (forwarded_as_the_only_attachment, 1),
    ],
)
def test_a_forwarded_email_can_have_25_levels_and_not_26(
    forward: Callable[[bytes], bytes],
    levels_added: int,
) -> None:
    one_level = email_with().as_bytes()
    allowed, too_deep = one_level, forwarded_as_the_whole_body(one_level)
    for _ in range(24 // levels_added):
        allowed, too_deep = forward(allowed), forward(too_deep)

    assert files_in(allowed)
    with pytest.raises(NotAcceptedError, match="too many parts"):
        files_in(too_deep)


@pytest.mark.parametrize(
    ("forward", "parts_added"),
    [
        (forwarded_beside_a_text, 3),
        (forwarded_as_the_whole_body, 1),
        (forwarded_as_the_only_attachment, 1),
    ],
)
def test_a_forwarded_email_can_have_1000_parts_and_not_1001(
    forward: Callable[[bytes], bytes],
    parts_added: int,
) -> None:
    parts = 1000 - parts_added

    assert files_in(forward(with_parts_side_by_side(parts)))
    with pytest.raises(NotAcceptedError, match="too many parts"):
        files_in(forward(with_parts_side_by_side(parts + 1)))


def test_an_email_can_be_forwarded_ten_times() -> None:
    invoice = message_from_string(IN_THE_TEXT, EmailMessage, policy=default)

    files = files_in(forwarded(invoice, 10).as_bytes())

    assert len(files) == 21
    assert files[-1] == ("invoice.pdf", PDF)


def test_an_email_can_have_many_parts_with_long_headers() -> None:
    assert len(files_in(with_long_types_in_all(30))) == 30


def test_a_long_list_of_receivers_does_not_stop_an_email() -> None:
    receivers = ",\n ".join(["omar@halvermere.example"] * 20_000)
    content = f"To: {receivers}\n{IN_THE_TEXT}".encode()

    assert files_in(content) == [("invoice.pdf", PDF)]


class CoreStandIn:
    def __init__(self) -> None:
        self.taken: list[str] = []
        self.message_ids: list[str] = []
        self.meanwhile: Callable[[], object] = lambda: None
        self.empty_answers = 0
        self.refuses = False
        self.slow_bytes = 0
        self.breaks_off = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        email = await Request(scope, receive).json()
        names = [file["file_name"] for file in email["attachments"]]
        self.taken += names
        self.message_ids.append(email["message_id"])
        self.meanwhile()
        saved: dict[str, object] = {
            "id": str(uuid4()),
            "message_id": email["message_id"],
            "sender": email["sender"],
            "subject": email["subject"],
            "received_at": "2026-12-30T12:00:00Z",
            "attachments": [
                {
                    "id": str(uuid4()),
                    "id_in_email": "1",
                    "file_name": name,
                    "document_id": str(uuid4()),
                    "not_accepted_because": None,
                    "invoices": [{"id": INVOICE_ID, "state": "received"}],
                }
                for name in names
            ],
        }
        is_empty = self.empty_answers > 0
        self.empty_answers -= 1
        body = b"" if is_empty else json.dumps(saved).encode()
        status = 409 if self.refuses else 202
        answer = StreamingResponse(self.slowly(body), status)
        await answer(scope, receive, send)

    async def slowly(self, body: bytes) -> AsyncIterator[bytes]:
        for _ in range(self.slow_bytes):
            yield b" "
            await asyncio.sleep(0.05)
        if self.breaks_off:
            yield b"{"
            raise ConnectionAbortedError
        yield body


def run_against(core: CoreStandIn, folder: Path) -> None:
    with serve(core) as url:
        main([str(folder), "--port", url.rpartition(":")[2]])


def write_one(path: Path, file: str) -> None:
    path.write_bytes(email_with((file, PDF)).as_bytes())


def files_under(folder: Path) -> list[str]:
    return [
        name
        for path in sorted(folder.glob("*.eml"))
        for name, _ in files_in(path.read_bytes())
    ]


@pytest.mark.parametrize("way", ["writes in it", "replaces it"])
def test_an_email_that_takes_the_name_of_the_one_handed_in_is_handed_in_too(
    way: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    path = tmp_path / "new.eml"
    write_one(path, "first.pdf")
    core = CoreStandIn()

    def save_another() -> None:
        core.meanwhile = lambda: None
        write_one(tmp_path / "saving", "second.pdf")
        if way == "writes in it":
            path.write_bytes((tmp_path / "saving").read_bytes())
        else:
            (tmp_path / "saving").replace(path)

    core.meanwhile = save_another

    run_against(core, tmp_path)
    left = files_under(tmp_path)
    run_against(core, tmp_path)

    assert left == ["second.pdf"]
    assert core.taken == ["first.pdf", "second.pdf"]
    assert files_under(tmp_path) == []
    assert files_under(tmp_path / "done") == ["second.pdf"]


@pytest.mark.parametrize("target", ["done", "not-accepted"])
@pytest.mark.parametrize(
    "moment",
    ["just before the move", "after the run", "just before the same one is moved"],
)
def test_an_email_written_in_a_file_that_is_moved_is_handed_in_too(
    moment: str,
    target: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    write_one(tmp_path / "new.eml", "first.pdf")
    first = (tmp_path / "new.eml").read_bytes()
    second = email_with(("second.pdf", PDF)).as_bytes()
    core = CoreStandIn()
    core.refuses = target == "not-accepted"
    move = Path.replace
    moved: list[Path] = []

    def write_and_move(path: Path, to: Path) -> Path:
        if path.suffix == ".eml":
            if moment == "just before the move":
                path.write_bytes(second)
            elif moment == "just before the same one is moved" and moved:
                moved[0].write_bytes(second)
            moved.append(to)
        return move(path, to)

    monkeypatch.setattr(Path, "replace", write_and_move)
    run_against(core, tmp_path)
    if moment != "just before the move":
        assert "Another program" not in capsys.readouterr().out
        if moment == "after the run":
            moved[0].write_bytes(second)
        (tmp_path / "new.eml").write_bytes(first)
        run_against(core, tmp_path)

    [left] = tmp_path.glob("*.eml")
    assert files_in(left.read_bytes()) == [("second.pdf", PDF)]
    assert (
        f"  Another program has written in {target}/{moved[0].name}. That file is now"
        f" {left.name}. Run the program again to hand it in.\n"
    ) in capsys.readouterr().out
    kept = {path.name for path in (tmp_path / target).iterdir()}
    reasons = {path.with_suffix(".txt").name for path in moved}
    assert kept == {path.name for path in moved[1:]} | (
        reasons if target == "not-accepted" else set()
    )

    run_against(core, tmp_path)

    assert core.taken[-1] == "second.pdf"
    assert files_under(tmp_path) == []


def test_an_answer_that_cannot_be_read_does_not_stop_the_other_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    write_one(tmp_path / "1.eml", "first.pdf")
    write_one(tmp_path / "2.eml", "second.pdf")
    core = CoreStandIn()
    core.empty_answers = 1

    with pytest.raises(SystemExit) as stop:
        run_against(core, tmp_path)

    assert stop.value.code == 1
    assert core.taken == ["first.pdf", "second.pdf"]
    assert files_under(tmp_path) == ["first.pdf"]
    assert capsys.readouterr().err.startswith("1.eml: left in the folder.")


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows does not replace a file that is open",
)
def test_an_email_replaced_while_it_is_read_never_gets_the_identity_of_another(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    path = tmp_path / "new.eml"
    first, second = (
        b"From: billing@birch.example\nContent-Type: application/pdf\n"
        b"Content-Disposition: attachment; filename=%s\n\n%%PDF-1.7\n" % name
        for name in (b"first.pdf", b"second.pdf")
    )
    path.write_bytes(first)
    (tmp_path / "saving").write_bytes(second)
    core = CoreStandIn()
    open_path = cast("Callable[..., IO[bytes]]", Path.open)

    def open_and_replace(opened: Path, *how: object, **more: object) -> IO[bytes]:
        file = open_path(opened, *how, **more)
        if opened == path and (tmp_path / "saving").exists():
            (tmp_path / "saving").replace(path)
        return file

    monkeypatch.setattr(Path, "open", open_and_replace)

    run_against(core, tmp_path)
    run_against(core, tmp_path)

    assert core.taken == ["first.pdf", "second.pdf"]
    assert core.message_ids == [
        f"sha256:{sha256(content).hexdigest()}" for content in (first, second)
    ]


def same_ending(_: int) -> str:
    return "0123456789abcdef"


def in_the_way(target: Path, step: str, content: bytes) -> Path:
    if step == "the folder":
        target.write_bytes(b"")
        return target
    place = target / f"new-{same_ending(8)}-{sha256(content).hexdigest()[:16]}.eml"
    place.mkdir(parents=True)
    return place


@pytest.mark.parametrize("step", ["the folder", "the last move"])
@pytest.mark.parametrize("target", ["done", "not-accepted"])
def test_a_file_that_cannot_be_moved_is_named_as_it_is_now(
    target: str,
    step: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    write_one(tmp_path / "new.eml", "first.pdf")
    content = (tmp_path / "new.eml").read_bytes()
    obstacle = in_the_way(tmp_path / target, step, content)
    monkeypatch.setattr(inbox, "token_hex", same_ending)
    core = CoreStandIn()
    core.refuses = target == "not-accepted"

    for _ in range(3):
        [before] = tmp_path.glob("*.eml")
        with pytest.raises(SystemExit) as stop:
            run_against(core, tmp_path)

        [now] = tmp_path.glob("*.eml")
        shown = capsys.readouterr()
        assert stop.value.code == 1
        assert f"{before.name}: not moved to {target}. " in shown.err
        assert f"The file is still in the folder, as {now.name}. " in shown.err
        assert ("The e-mail is saved. " in shown.err) == (target == "done")
        assert (f"first.pdf: invoice {INVOICE_ID}" in shown.out) == (target == "done")
        assert len(now.name) <= len("new-0123456789abcdef.eml")
    obstacle.rename(tmp_path / "out of the way")
    run_against(core, tmp_path)

    kept = [path.suffix for path in (tmp_path / target).iterdir()]
    assert list(tmp_path.glob("*.eml")) == []
    assert sorted(kept) == ([".eml"] if target == "done" else [".eml", ".txt"])


@pytest.mark.parametrize(
    ("way", "message"),
    [
        ("never ends", "whole answer within 1 seconds. The e-mail may be saved. "),
        (
            "breaks off",
            "whole answer. The e-mail may be saved. Run the program again. ",
        ),
    ],
)
def test_an_email_without_a_whole_answer_in_time_stays_in_the_folder(
    way: str,
    message: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    monkeypatch.setattr(inbox, "ANSWER_SECONDS", 1)
    write_one(tmp_path / "new.eml", "first.pdf")
    core = CoreStandIn()
    core.slow_bytes = 60 if way == "never ends" else 0
    core.breaks_off = way == "breaks off"

    with pytest.raises(SystemExit) as stop:
        run_against(core, tmp_path)

    assert stop.value.code == 1
    assert files_under(tmp_path) == ["first.pdf"]
    shown = capsys.readouterr().err
    assert (
        f"new.eml: left in the folder. The core service did not give its {message}"
        in shown
    )


def test_a_file_that_is_gone_after_it_was_handed_in_still_shows_its_invoice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    path = tmp_path / "new.eml"
    write_one(path, "first.pdf")
    core = CoreStandIn()
    core.meanwhile = path.unlink

    run_against(core, tmp_path)

    assert capsys.readouterr().out.splitlines() == [
        "new.eml: handed in",
        f"  first.pdf: invoice {INVOICE_ID}, received",
        "  The file is no longer in the folder. Another run may have moved it.",
    ]


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows has no such rights for a file",
)
def test_only_the_owner_can_read_what_the_program_has_moved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    write_one(tmp_path / "whole.eml", "first.pdf")
    (tmp_path / "broken.eml").write_bytes(b"")
    for path in tmp_path.iterdir():
        path.chmod(0o644)

    run_against(CoreStandIn(), tmp_path)

    kept = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert sorted(path.suffix for path in kept) == [".eml", ".eml", ".txt"]
    assert {path.stat().st_mode & 0o777 for path in kept} == {0o600}


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="Windows has no such rights for a folder, and root can read every folder",
)
@pytest.mark.parametrize(
    ("rights", "expected"),
    [
        (0o300, (2, "{folder} cannot be read: Permission denied")),
        (0o600, (1, "new.eml: left in the folder. [Errno 13] Permission denied")),
    ],
    ids=["no list of the files", "no file"],
)
def test_a_folder_that_cannot_be_read_gives_a_plain_message(
    rights: int,
    expected: tuple[int, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    folder = tmp_path / "inbox"
    folder.mkdir()
    write_one(folder / "new.eml", "first.pdf")
    folder.chmod(rights)

    with pytest.raises(SystemExit) as stop:
        main([str(folder)])
    folder.chmod(0o700)

    code, message = expected
    assert stop.value.code == code
    assert message.format(folder=folder) in capsys.readouterr().err


@pytest.mark.parametrize("port", ["0", "65536"])
def test_a_port_that_does_not_exist_gives_a_plain_message(
    port: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path), "--port", port])

    assert stop.value.code == 2
    assert f"{port} is not a port from 1 to 65535" in capsys.readouterr().err


@pytest.mark.parametrize("character", ["\N{EURO SIGN}", "\n", "å"])
def test_a_delivery_key_that_cannot_be_sent_stops_the_program_at_the_start(
    character: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "first.eml"
    path.write_bytes(email_with(("invoice.pdf", PDF)).as_bytes())
    key = f"{'secret' * 6}{character}{'secret' * 6}"
    monkeypatch.setenv("DELIVERY_KEY", key)

    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path)])

    shown = capsys.readouterr().err
    assert stop.value.code == 2
    assert "The setting DELIVERY_KEY has" in shown
    assert "secret" not in shown
    assert path.exists()


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows can refuse a path of more than 260 characters",
)
def test_a_long_file_name_is_printed_whole(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    start = "Invoice " * 27
    for number in (1, 2):
        path = tmp_path / f"{start}\N{ZERO WIDTH SPACE}({number}).eml"
        path.write_bytes(b"")

    main([str(tmp_path)])

    first, second = capsys.readouterr().out.splitlines()
    assert first.startswith(f"{start} (1).eml: not accepted.")
    assert second.startswith(f"{start} (2).eml: not accepted.")


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="macOS and Windows have no such file names",
)
def test_a_file_name_that_cannot_be_printed_does_not_stop_the_other_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DELIVERY_KEY", "secret" * 6)
    for name in (b"1 f\xf6r.eml", b"2.eml"):
        (tmp_path / os.fsdecode(name)).write_bytes(b"")

    main([str(tmp_path)])

    first, second = capsys.readouterr().out.splitlines()
    assert first.startswith("1 f r.eml: not accepted.")
    assert second.startswith("2.eml: not accepted.")
    assert [path.name for path in tmp_path.iterdir()] == ["not-accepted"]

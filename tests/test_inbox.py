import itertools
import json
import os
import re
import sys
from base64 import b64decode, b64encode
from email import message_from_bytes, message_from_string
from email.message import EmailMessage
from email.policy import default
from uuid import uuid4
lazy from collections.abc import Callable
lazy from pathlib import Path

import pytest
from starlette.requests import Request
from starlette.responses import Response
lazy from starlette.types import Receive, Scope, Send

from invoice_approval.inbox import main, read_email, read_email_file
from invoice_approval.records import NotAcceptedError
from tests.foundry_stand_in import serve

PDF = b"%PDF-1.7 invoice"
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
    tmp_path: Path,
) -> None:
    left = IN_THE_TEXT[: IN_THE_TEXT.index(last_part_left) + len(last_part_left)]
    path = tmp_path / "cut.eml"
    path.write_bytes(left.replace("\n", line_end).encode())

    with pytest.raises(NotAcceptedError, match="Save the e-mail as a file once more"):
        read_email_file(path, "digest")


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
    tmp_path: Path,
) -> None:
    path = tmp_path / "broken.eml"
    path.write_bytes(content)

    with pytest.raises(NotAcceptedError, match="Save the e-mail as a file once more"):
        read_email_file(path, "digest")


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
    tmp_path: Path,
) -> None:
    path = tmp_path / "large.eml"
    path.write_bytes(content)

    with pytest.raises(NotAcceptedError, match="too much text in the headers"):
        read_email_file(path, "digest")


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
    tmp_path: Path,
) -> None:
    path = tmp_path / "parts.eml"
    path.write_bytes(content)

    with pytest.raises(NotAcceptedError, match="too many parts"):
        read_email_file(path, "digest")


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
        self.meanwhile: Callable[[], object] = lambda: None
        self.empty_answers = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        email = await Request(scope, receive).json()
        self.taken += [file["file_name"] for file in email["attachments"]]
        self.meanwhile()
        saved: dict[str, object] = {
            "id": str(uuid4()),
            "message_id": email["message_id"],
            "sender": email["sender"],
            "subject": email["subject"],
            "received_at": "2026-12-30T12:00:00Z",
            "attachments": [],
        }
        is_empty = self.empty_answers > 0
        self.empty_answers -= 1
        answer = Response(b"" if is_empty else json.dumps(saved), 202)
        await answer(scope, receive, send)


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

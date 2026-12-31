import asyncio
import json
import os
import re
import sys
from argparse import ArgumentParser
from base64 import b64encode
from contextlib import suppress
from email import message_from_bytes
from email.headerregistry import HeaderRegistry
from email.message import EmailMessage
from email.policy import EmailPolicy
from functools import cache, partial
from hashlib import sha256
from http import HTTPStatus
from itertools import count, islice
from pathlib import Path
from secrets import token_hex
from typing import NamedTuple, Self, cast, override
lazy from collections.abc import Callable, Iterator, Sequence
lazy from email.headerregistry import BaseHeader
lazy from email.message import MIMEPart
lazy from email.policy import Policy as AnyPolicy

import httpx2
from pydantic import ValidationError

from invoice_approval.emails import (
    MAX_ATTACHMENTS,
    MAX_REQUEST_BYTES,
    SavedEmail,
    printable,
)
from invoice_approval.private_files import write_over
from invoice_approval.records import NotAcceptedError
from invoice_approval.sign_in import (
    DELIVERY_KEY,
    DELIVERY_KEY_HEADER,
    SettingError,
    read_delivery_key,
)

DONE = "done"
NOT_ACCEPTED = "not-accepted"
ANSWER_SECONDS = 60
LAST_PORT = 65535
RIGHTS_OF_THE_OWNER = 0o700
ENDING_FROM_AN_EARLIER_RUN = re.compile(r"(?:-[0-9a-f]{16})+$")
PART_HEADER = re.compile(r"(?:^|[\r\n])content-type:", re.IGNORECASE)
MESSAGE_ID = re.compile(r"<[!-;=?-~]{1,800}>")
MOST_IN_A_HEADER = 8 * 1024
MOST_IN_ALL_HEADERS = 256 * 1024
HEADERS_TOO_LARGE = (
    "The e-mail has too much text in the headers that the program reads. The most is"
    f" {MOST_IN_A_HEADER // 1024} KB in one and {MOST_IN_ALL_HEADERS // 1024} KB in all"
    " of them, with those of its parts and of the e-mails attached to it."
)
MOST_PARTS = 1000
MOST_LEVELS = 25
TOO_MANY_PARTS = (
    f"The e-mail has too many parts. The most is {MOST_PARTS} in all and {MOST_LEVELS}"
    " inside each other, with those of the e-mails attached to it."
)
TOO_LARGE = (
    f"The e-mail is larger than the {MAX_REQUEST_BYTES // 1_000_000} MB that the core"
    " service takes."
)
TOO_MANY_FILES = (
    f"The e-mail has more than {MAX_ATTACHMENTS} attached files, counting the e-mails"
    " attached to it and the files in them. Send the files in several e-mails."
)
EXIT_CODE_WHEN_STOPPED = 130
REFUSED = {
    HTTPStatus.CONFLICT,
    HTTPStatus.CONTENT_TOO_LARGE,
    HTTPStatus.UNPROCESSABLE_CONTENT,
}


class NoAnswerError(Exception):
    pass


class NotMovedError(Exception):
    pass


class AttachedFile(NamedTuple):
    name: str
    content: bytes
    is_email: bool
    level: int


class MessageWithUnopenedEmails(EmailMessage):
    def __init__(self, level: int, policy: Policy) -> None:
        super().__init__(policy)
        self.place_at(level)

    def place_at(self, level: int) -> None:
        if level > MOST_LEVELS:
            raise NotAcceptedError(TOO_MANY_PARTS)
        self.level = level

    @override
    def attach(self, payload: MIMEPart) -> None:
        part = cast("Self", payload)
        part.place_at(self.level + 1)
        super().attach(part)

    @override
    def get_content_type(self) -> str:
        if self.is_attached_email():
            return "application/octet-stream"
        return super().get_content_type()

    def is_attached_email(self) -> bool:
        return super().get_content_type().startswith("message/")


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.inbox",
        description="Hand in each .eml file in a folder to the core service on this"
        f" computer, with the key in the setting {DELIVERY_KEY}. The file then moves"
        f" to {DONE} or {NOT_ACCEPTED} in that folder.",
    )
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args(arguments)
    if not 0 < options.port <= LAST_PORT:
        parser.error(f"{options.port} is not a port from 1 to {LAST_PORT}")
    if not options.folder.is_dir():
        parser.error(f"{options.folder} is not a folder")
    try:
        key = read_delivery_key(os.environ)
    except SettingError as error:
        parser.error(str(error))
    try:
        paths = sorted(path for path in options.folder.iterdir() if is_email_file(path))
    except OSError as error:
        parser.error(f"{options.folder} cannot be read: {error.strerror}")
    if not paths:
        sys.stdout.write(f"There is no .eml file in {options.folder}\n")
    try:
        left = [path for path in paths if not take_in(path, options.port, key)]
    except KeyboardInterrupt:
        sys.stderr.write("Stopped. Run the same command again to go on.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)
    if left:
        sys.exit(1)


def is_email_file(path: Path) -> bool:
    return path.suffix.lower() == ".eml" and path.info.is_file()


def take_in(path: Path, port: int, key: str) -> bool:
    name = printable(path.name)
    try:
        content, digest = read_file(path)
        lines, reason = hand_in_file(name, content, digest, port, key)
    except FileNotFoundError:
        sys.stdout.write(f"{name}: moved by another run\n")
        return True
    except (NoAnswerError, OSError) as error:
        sys.stderr.write(f"{name}: left in the folder. {error}\n")
        return False
    fault = None
    try:
        lines.extend(move(path, digest, reason))
    except NotMovedError as error:
        fault = error
    finally:
        sys.stdout.writelines(lines)
    if fault is not None:
        sys.stdout.flush()
        sys.stderr.write(f"{name}: {fault}\n")
    return fault is None


def read_file(path: Path) -> tuple[bytes, str]:
    with path.open("rb") as file:
        content = file.read(MAX_REQUEST_BYTES + 1)
        digest = sha256(content)
        while more := file.read(MAX_REQUEST_BYTES):
            digest.update(more)
    return content, digest.hexdigest()


def hand_in_file(
    name: str,
    content: bytes,
    digest: str,
    port: int,
    key: str,
) -> tuple[list[str], str | None]:
    try:
        saved = hand_in(read_email_file(content, digest), port, key)
    except NotAcceptedError as refusal:
        return [f"{name}: not accepted. {refusal}\n"], f"{refusal}\n"
    return [f"{name}: handed in\n", *lines_about(saved)], None


def move(path: Path, digest: str, reason: str | None) -> Iterator[str]:
    folder = path.parent / (DONE if reason is None else NOT_ACCEPTED)
    stem = ENDING_FROM_AN_EARLIER_RUN.sub("", path.stem)[:50]
    now = path
    try:
        folder.mkdir(exist_ok=True)
        now = path.rename(path.with_name(f"{stem}-{token_hex(8)}.eml"))
        _, digest_now = read_file(now)
        if digest_now != digest:
            yield (
                f"  Another file has taken its name. That file is left as"
                f" {printable(now.name)}. Run the program again to hand it in.\n"
            )
            return
        kept = folder / f"{now.stem}-{digest[:16]}.eml"
        if reason is not None:
            write_over(kept.with_suffix(".txt"), reason.encode())
        if not now.is_symlink():
            with suppress(OSError):
                now.chmod(now.stat().st_mode & RIGHTS_OF_THE_OWNER)
        now.replace(kept)
    except OSError as error:
        if not now.exists():
            gone = "The file is no longer in the folder. Another run may have moved it."
            yield f"  {gone}\n"
            return
        saved = "The e-mail is saved. " if reason is None else ""
        message = (
            f"not moved to {folder.name}. {saved}The file is still in the folder, as"
            f" {printable(now.name)}. Correct the fault, and run the program again."
            f" {error}"
        )
        raise NotMovedError(message) from error
    try:
        yield from take_back_other_emails(folder, digest)
    except OSError as error:
        message = (
            f"moved to {folder.name}, as {printable(kept.name)}. The program could not"
            " see if another program has written in a file with that e-mail, or could"
            f" not move the file back. {error}"
        )
        raise NotMovedError(message) from error


def take_back_other_emails(folder: Path, digest: str) -> Iterator[str]:
    for kept in sorted(folder.glob(f"*-{digest[:16]}.eml")):
        if not is_email_file(kept):
            continue
        try:
            _, digest_now = read_file(kept)
            if digest_now == digest:
                continue
            stem = ENDING_FROM_AN_EARLIER_RUN.sub("", kept.stem)
            left = kept.rename(folder.with_name(f"{stem}-{token_hex(8)}.eml"))
        except FileNotFoundError:
            continue
        yield (
            f"  Another program has written in {folder.name}/{printable(kept.name)}."
            f" That file is now {printable(left.name)}. Run the program again to hand"
            " it in.\n"
        )


def read_email_file(content: bytes, digest: str) -> dict[str, object]:
    if len(content) > MAX_REQUEST_BYTES:
        raise NotAcceptedError(TOO_LARGE)
    try:
        return read_email(content, digest)
    except NotAcceptedError:
        raise
    except Exception as error:
        message = (
            "The file is not a complete e-mail. Save the e-mail as a file once more,"
            f" and put that file in the folder. The fault: {error!r:.200}"
        )
        raise NotAcceptedError(message) from error


def read_email(content: bytes, digest: str) -> dict[str, object]:
    policy_from = policies_with_limits()
    message = read_message(content, policy_from(1))
    if message["From"] is None:
        fault = "it has no From line"
        raise ValueError(fault)
    files = files_of(message)
    if message.is_attached_email():
        [whole_body] = files
        inside = files_inside(whole_body, policy_from)
        if inside is None:
            fault = "the e-mail that is its whole body is not complete"
            raise ValueError(fault)
        files = [whole_body._replace(content=b"", is_email=False), *inside]
    message_id = str(message["Message-ID"] or "").strip()
    listed = islice(with_files_inside(files, policy_from), MAX_ATTACHMENTS + 1)
    return {
        "message_id": message_id
        if MESSAGE_ID.fullmatch(message_id)
        else f"sha256:{digest}",
        "sender": str(message["From"]),
        "subject": str(message["Subject"] or ""),
        "attachments": [
            {
                "id_in_email": str(place),
                "file_name": name,
                "content": b64encode(content).decode(),
            }
            for place, (name, content) in enumerate(listed, start=1)
        ],
    }


type Policy = AnyPolicy[MessageWithUnopenedEmails]
type PolicyFromLevel = Callable[[int], Policy]


def policies_with_limits() -> PolicyFromLevel:
    parse = HeaderRegistry()
    left = MOST_IN_ALL_HEADERS
    parts = count(1)

    @cache
    def parse_within_limits(name: str, value: str) -> BaseHeader:
        nonlocal left
        left -= len(value)
        if len(value) > MOST_IN_A_HEADER or left < 0:
            raise NotAcceptedError(HEADERS_TOO_LARGE)
        return parse(name, value)

    def make_part(level: int, policy: Policy) -> MessageWithUnopenedEmails:
        if next(parts) > MOST_PARTS:
            raise NotAcceptedError(TOO_MANY_PARTS)
        return MessageWithUnopenedEmails(level, policy)

    def policy_from(level: int) -> Policy:
        return EmailPolicy(
            raise_on_defect=True,
            message_factory=partial(make_part, level),
            header_factory=parse_within_limits,
        )

    return policy_from


def read_message(content: bytes, policy: Policy) -> MessageWithUnopenedEmails:
    message = message_from_bytes(content, policy=policy)
    if fault := fault_the_parser_accepts(content, message):
        raise ValueError(fault)
    return message


def fault_the_parser_accepts(content: bytes, message: EmailMessage) -> str | None:
    if b"" not in content.splitlines():
        return "no blank line ends its headers"
    if not message.keys():
        return "it has no headers"
    for part in message.walk():
        if PART_HEADER.search(f"{part.preamble}\n{part.epilogue}"):
            return "it has a part before its first boundary or after its last"
    return None


def files_of(message: MessageWithUnopenedEmails) -> list[AttachedFile]:
    files: list[AttachedFile] = []
    for part in message.walk():
        content = part.get_payload(decode=True)
        if isinstance(content, bytes) and not is_text_of_the_email(part):
            name = part.get_filename("")
            is_email = part.is_attached_email() or name.lower().endswith(".eml")
            files.append(AttachedFile(name, content, is_email, part.level))
    return files


def with_files_inside(
    files: list[AttachedFile],
    policy_from: PolicyFromLevel,
) -> Iterator[tuple[str, bytes]]:
    left = files[::-1]
    while left:
        file = left.pop()
        inside = files_inside(file, policy_from)
        yield file.name, file.content if inside is None else b""
        left += reversed(inside or [])


def files_inside(
    file: AttachedFile,
    policy_from: PolicyFromLevel,
) -> list[AttachedFile] | None:
    if not file.is_email:
        return None
    try:
        return files_of(read_message(file.content, policy_from(file.level + 1)))
    except RecursionError, ValueError:
        return None


def is_text_of_the_email(part: EmailMessage) -> bool:
    content_type = str(part["Content-Type"] or part.get_default_type())
    return (
        content_type.lower().startswith("text")
        and part.get_filename() is None
        and not part.is_attachment()
    )


def hand_in(email: dict[str, object], port: int, key: str) -> SavedEmail:
    body = json.dumps(email).encode()
    if len(body) > MAX_REQUEST_BYTES:
        raise NotAcceptedError(TOO_LARGE)
    try:
        answer = asyncio.run(post(body, port, key))
    except httpx2.ConnectError:
        message = (
            f"No core service answers at 127.0.0.1:{port}. Start it, or name its"
            " port with --port."
        )
        raise NoAnswerError(message) from None
    except TimeoutError:
        message = (
            f"The core service did not give its whole answer within {ANSWER_SECONDS}"
            " seconds. The e-mail may be saved. Run the program again."
        )
        raise NoAnswerError(message) from None
    except httpx2.HTTPError as error:
        message = (
            "The core service did not give its whole answer. The e-mail may be saved."
            f" Run the program again. {error!r}"
        )
        raise NoAnswerError(message) from None
    text = answer.content.decode(errors="replace")
    message = f"The core service answered {answer.status_code}: {text}"
    if answer.status_code in REFUSED:
        files = cast("list[object]", email["attachments"])
        too_many = len(files) > MAX_ATTACHMENTS
        raise NotAcceptedError(TOO_MANY_FILES if too_many else message)
    if answer.status_code != HTTPStatus.ACCEPTED:
        raise NoAnswerError(message)
    try:
        return SavedEmail.model_validate_json(text)
    except ValidationError:
        message = (
            f"The answer at 127.0.0.1:{port} does not say what was saved. Look at the"
            " port, and run the program again."
        )
        raise NoAnswerError(message) from None


async def post(body: bytes, port: int, key: str) -> httpx2.Response:
    async with (
        asyncio.timeout(ANSWER_SECONDS),
        httpx2.AsyncClient(timeout=None, trust_env=False) as client,
    ):
        return await client.post(
            f"http://127.0.0.1:{port}/emails",
            content=body,
            headers={"Content-Type": "application/json", DELIVERY_KEY_HEADER: key},
        )


def lines_about(saved: SavedEmail) -> Iterator[str]:
    if not saved.attachments:
        yield "  no attached files\n"
    for attachment in saved.attachments:
        name = attachment.file_name.strip() or "a file without a name"
        if attachment.not_accepted_because is not None:
            yield f"  {name}: not accepted. {attachment.not_accepted_because}\n"
        for invoice in attachment.invoices:
            yield f"  {name}: invoice {invoice.id}, {invoice.state}\n"


if __name__ == "__main__":
    main()

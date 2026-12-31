import os
import sys
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import BinaryIO, Self
lazy from collections.abc import Generator
lazy from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from invoice_approval.reading.reader import InvoiceReading, WhyNotRead

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

FAR_AFTER_THE_END = 2**30


@dataclass(frozen=True)
class Run:
    reader: str
    command: str
    commit: str
    versions: str
    computer: str
    samples: str
    is_held_back: bool
    code_checksum: str
    model_checksum: str


@dataclass(frozen=True)
class Start:
    run: Run
    at: datetime


@dataclass(frozen=True)
class Attempt:
    file: str
    seconds: float
    reading: InvoiceReading | None = None
    not_read: str | None = None

    @classmethod
    def of(
        cls,
        file: str,
        seconds: float,
        result: InvoiceReading | WhyNotRead,
    ) -> Self:
        if isinstance(result, WhyNotRead):
            return cls(file, seconds, not_read=result.name)
        return cls(file, seconds, reading=result)

    @property
    def result(self) -> InvoiceReading | WhyNotRead:
        return self.reading or WhyNotRead[self.not_read or ""]


START = TypeAdapter(Start)
ATTEMPT = TypeAdapter(Attempt)


class ProgressError(Exception):
    pass


@contextmanager
def progress_in(path: Path, run: Run) -> Generator[Progress]:
    with path.open("a+b") as file:
        _lock(file, path)
        yield Progress(file, path, run)


def _lock(file: BinaryIO, path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.lseek(file.fileno(), FAR_AFTER_THE_END, os.SEEK_SET)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            is_own = True
        else:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            is_own = os.path.samestat(path.stat(), os.fstat(file.fileno()))
    except BlockingIOError, FileNotFoundError, PermissionError:
        is_own = False
    if not is_own:
        message = (
            f"another run uses {path}. Run the command again when that run has ended,"
            " or give the report another name"
        )
        raise ProgressError(message)


class Progress:
    def __init__(self, file: BinaryIO, path: Path, run: Run) -> None:
        self._file = file
        self._path = path
        self.attempts: dict[str, Attempt] = {}
        file.seek(0)
        whole_lines = file.read().rpartition(b"\n")[0]
        if not whole_lines:
            self.started_at = datetime.now(UTC)
            file.truncate(0)
            self._save(START.dump_json(Start(run, self.started_at)))
            return
        first, *others = whole_lines.split(b"\n")
        try:
            start = START.validate_json(first)
            attempts = [ATTEMPT.validate_json(line) for line in others]
        except ValidationError:
            message = f"{path} is not the progress of a report"
            raise ProgressError(message) from None
        if start.run != run:
            message = (
                f"{path} belongs to a run with other code, settings, invoices or "
                "computer. Delete it, or give the report another name"
            )
            raise ProgressError(message)
        file.truncate(len(whole_lines) + 1)
        self.started_at = start.at
        self.attempts = {attempt.file: attempt for attempt in attempts}

    def add(self, attempt: Attempt) -> None:
        self._save(ATTEMPT.dump_json(attempt, exclude_none=True))
        self.attempts[attempt.file] = attempt

    def delete(self) -> None:
        if sys.platform == "win32":
            self._file.close()
            with suppress(PermissionError):
                self._path.unlink(missing_ok=True)
        else:
            self._path.unlink(missing_ok=True)

    def _save(self, line: bytes) -> None:
        self._file.write(line + b"\n")
        self._file.flush()

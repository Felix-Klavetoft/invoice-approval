import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Self
lazy from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from invoice_approval.reading.reader import InvoiceReading, WhyNotRead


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


class Progress:
    def __init__(self, file: Path, run: Run) -> None:
        self._file = file
        self.attempts: dict[str, Attempt] = {}
        whole_lines = file.read_bytes().rpartition(b"\n")[0] if file.exists() else b""
        if not whole_lines:
            self.started_at = datetime.now(UTC)
            file.write_bytes(START.dump_json(Start(run, self.started_at)) + b"\n")
            return
        first, *others = whole_lines.split(b"\n")
        try:
            start = START.validate_json(first)
            attempts = [ATTEMPT.validate_json(line) for line in others]
        except ValidationError:
            message = f"{file} is not the progress of a report"
            raise ProgressError(message) from None
        if start.run != run:
            message = (
                f"{file} belongs to a run with other code, settings, invoices or "
                "computer. Delete it, or give the report another name"
            )
            raise ProgressError(message)
        os.truncate(file, len(whole_lines) + 1)
        self.started_at = start.at
        self.attempts = {attempt.file: attempt for attempt in attempts}

    def add(self, attempt: Attempt) -> None:
        with self._file.open("ab") as file:
            file.write(ATTEMPT.dump_json(attempt, exclude_none=True) + b"\n")
        self.attempts[attempt.file] = attempt

    def delete(self) -> None:
        self._file.unlink(missing_ok=True)

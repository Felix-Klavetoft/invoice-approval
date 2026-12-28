from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from simulated_foundry.contents import digest
from simulated_foundry.refusals import (
    ANALYZER,
    API_VERSION,
    FILE_NOT_SIMULATED,
    NO_CONTENT,
    NO_SUCH_OPERATION,
    NOT_A_PDF,
    RefusedError,
)
lazy from simulated_foundry.contents import Contents
lazy from simulated_foundry.page_text import Json

INTERNAL_ERROR: Json = {
    "code": "InternalServerError",
    "message": "An unexpected error occurred.",
}


@dataclass
class Operation:
    content: Json
    polls_left: int
    fails: bool
    id: str = field(default_factory=lambda: str(uuid4()))
    created_at: str = field(
        default_factory=lambda: f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
    )

    def poll(self) -> Json:
        if self.polls_left:
            self.polls_left -= 1
            return self.running()
        if self.fails:
            return {"id": self.id, "status": "Failed", "error": INTERNAL_ERROR}
        return {
            "id": self.id,
            "status": "Succeeded",
            "result": self._result([self.content]),
            "usage": {"documentPagesStandard": self.content["endPageNumber"]},
        }

    def running(self) -> Json:
        return {"id": self.id, "status": "Running", "result": self._result([])}

    def _result(self, contents: list[Json]) -> Json:
        return {
            "analyzerId": ANALYZER,
            "apiVersion": API_VERSION,
            "createdAt": self.created_at,
            "stringEncoding": "codePoint",
            "warnings": [],
            "contents": contents,
        }


@dataclass(frozen=True)
class Operations:
    contents: Contents
    running_polls: int
    fails: bool
    started: dict[str, Operation] = field(default_factory=dict[str, Operation])

    def start(self, body: bytes) -> Operation:
        if not body:
            raise RefusedError(NO_CONTENT)
        if not body.startswith(b"%PDF-"):
            raise RefusedError(NOT_A_PDF)
        if (content := self.contents.get(digest(body))) is None:
            raise RefusedError(FILE_NOT_SIMULATED)
        operation = Operation(content, self.running_polls, self.fails)
        self.started[operation.id] = operation
        return operation

    def poll(self, operation_id: str) -> Json:
        if operation := self.started.get(operation_id):
            return operation.poll()
        raise RefusedError(NO_SUCH_OPERATION)

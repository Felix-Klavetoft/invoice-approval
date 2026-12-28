import asyncio
from http import HTTPStatus
lazy from collections.abc import Mapping

import httpx2
from pydantic import BaseModel, JsonValue, ValidationError

ANSWER_SECONDS = 30.0
NO_ANSWER = "The core service does not answer. Try again in a moment."
NOT_KNOWN_IF_SAVED = (
    "The core service did not answer in time. The decision may have been saved. Open"
    " the invoice again to see."
)
NOT_WRITTEN_TO_FIT = "A value is not written in a way that can be saved."
NOT_THE_CORE = "The core service did not answer as expected."


class NoAnswerError(Exception):
    pass


class SignInEndedError(Exception):
    pass


class Problem(BaseModel):
    loc: tuple[str | int, ...]


class RefusedError(Exception):
    def __init__(self, status: int, detail: str, problems: tuple[Problem, ...]) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.problems = problems


class Refusal(BaseModel):
    detail: str | tuple[Problem, ...]


class Health(BaseModel):
    mode: str


class Core:
    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client

    async def mode(self) -> str:
        request = self._client.build_request("GET", "/healthz")
        return read(Health, await self._send(request, NO_ANSWER)).mode

    async def get(
        self,
        path: str,
        token: str,
        query: Mapping[str, str] | None = None,
    ) -> bytes:
        request = self._client.build_request(
            "GET",
            path,
            headers=signed_in_with(token),
            params=dict(query or {}),
        )
        return await self._send(request, NO_ANSWER)

    async def post(self, path: str, token: str, body: Mapping[str, JsonValue]) -> bytes:
        request = self._client.build_request(
            "POST",
            path,
            headers=signed_in_with(token),
            json=dict(body),
        )
        return await self._send(request, NOT_KNOWN_IF_SAVED)

    async def _send(self, request: httpx2.Request, too_late: str) -> bytes:
        try:
            async with asyncio.timeout(ANSWER_SECONDS):
                answer = await self._client.send(request)
        except httpx2.ConnectError:
            raise NoAnswerError(NO_ANSWER) from None
        except TimeoutError, httpx2.HTTPError:
            raise NoAnswerError(too_late) from None
        if not answer.is_success:
            raise refusal_of(answer.status_code, answer.content)
        return answer.content


def signed_in_with(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def client_of(port: int) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        base_url=f"http://127.0.0.1:{port}",
        timeout=None,
        trust_env=False,
    )


def read[Answer: BaseModel](kind: type[Answer], body: bytes) -> Answer:
    try:
        return kind.model_validate_json(body)
    except ValidationError:
        raise NoAnswerError(NOT_THE_CORE) from None


def refusal_of(status: int, body: bytes) -> Exception:
    if status == HTTPStatus.UNAUTHORIZED:
        return SignInEndedError()
    if status == HTTPStatus.SERVICE_UNAVAILABLE:
        return NoAnswerError(NO_ANSWER)
    detail = read(Refusal, body).detail
    if isinstance(detail, str):
        return RefusedError(status, detail, ())
    return RefusedError(status, NOT_WRITTEN_TO_FIT, detail)

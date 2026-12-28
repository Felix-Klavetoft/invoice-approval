import asyncio
import time
from http import HTTPStatus
from typing import ClassVar, Literal

import httpx2
from pydantic import BaseModel, ValidationError

from invoice_approval.reading.reader import NotReadError, WhyNotRead
from invoice_approval.reading.settings import ServiceSettings

MAX_ANSWER_TOKENS = 1024
MAX_ANSWER_BYTES = 1024 * 1024
MAX_SECONDS = 130.0
MODEL = "mlx-community/Qwen3-4B-Instruct-2507-4bit"

REFUSALS = {
    HTTPStatus.UNAUTHORIZED: WhyNotRead.KEY_REFUSED,
    HTTPStatus.FORBIDDEN: WhyNotRead.KEY_REFUSED,
    HTTPStatus.CONTENT_TOO_LARGE: WhyNotRead.TOO_LONG_FOR_MODEL,
    HTTPStatus.TOO_MANY_REQUESTS: WhyNotRead.GATEWAY_FAILED,
    HTTPStatus.GATEWAY_TIMEOUT: WhyNotRead.GATEWAY_SLOW,
}


class GatewaySettings(ServiceSettings):
    names: ClassVar = {
        "url": "READING_GATEWAY_URL",
        "key": "READING_GATEWAY_KEY",
        "model": "READING_GATEWAY_MODEL",
    }
    example: ClassVar = "http://127.0.0.1:8080"

    model: str = MODEL
    seconds: float = MAX_SECONDS


class Message(BaseModel):
    content: str


class Choice(BaseModel):
    message: Message
    finish_reason: Literal["stop", "length"]


class Completion(BaseModel):
    choices: tuple[Choice]


class Problem(BaseModel):
    code: str


class Refusal(BaseModel):
    error: Problem


class Gateway:
    def __init__(self, settings: GatewaySettings) -> None:
        self._settings = settings

    def deadline(self) -> float:
        return time.monotonic() + self._settings.seconds

    def ask(self, instructions: str, text: str, deadline: float) -> str:
        status, body = asyncio.run(self._post(instructions, text, deadline))
        if status != HTTPStatus.OK:
            raise NotReadError(_why_refused(status, body))
        try:
            [choice] = Completion.model_validate_json(body).choices
        except ValidationError:
            raise NotReadError(WhyNotRead.GATEWAY_ANSWER_UNKNOWN) from None
        if choice.finish_reason == "length":
            raise NotReadError(WhyNotRead.ANSWER_CUT_OFF)
        return choice.message.content

    async def _post(
        self,
        instructions: str,
        text: str,
        deadline: float,
    ) -> tuple[int, bytes]:
        settings = self._settings
        request = {
            "model": settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": text},
            ],
            "max_tokens": MAX_ANSWER_TOKENS,
            "temperature": 0,
        }
        key = settings.key.get_secret_value()
        body = bytearray()
        try:
            async with (
                asyncio.timeout(deadline - time.monotonic()),
                httpx2.AsyncClient(timeout=None, trust_env=False) as client,
                client.stream(
                    "POST",
                    f"{settings.url}/v1/chat/completions",
                    json=request,
                    headers={"Authorization": f"Bearer {key}"},
                ) as answer,
            ):
                async for piece in answer.aiter_bytes():
                    body += piece
                    if len(body) > MAX_ANSWER_BYTES:
                        raise NotReadError(WhyNotRead.GATEWAY_ANSWER_UNKNOWN)
                return answer.status_code, bytes(body)
        except TimeoutError:
            raise NotReadError(WhyNotRead.GATEWAY_SLOW) from None
        except httpx2.DecodingError:
            raise NotReadError(WhyNotRead.GATEWAY_ANSWER_UNKNOWN) from None
        except httpx2.HTTPError:
            raise NotReadError(WhyNotRead.GATEWAY_DOWN) from None


def _why_refused(status: int, body: bytes) -> WhyNotRead:
    if status in REFUSALS:
        return REFUSALS[HTTPStatus(status)]
    if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return WhyNotRead.GATEWAY_FAILED
    if status < HTTPStatus.BAD_REQUEST:
        return WhyNotRead.GATEWAY_ANSWER_UNKNOWN
    try:
        code = Refusal.model_validate_json(body).error.code
    except ValidationError:
        return WhyNotRead.GATEWAY_ANSWER_UNKNOWN
    if code == "context_length_exceeded":
        return WhyNotRead.TOO_LONG_FOR_MODEL
    return WhyNotRead.REQUEST_REFUSED

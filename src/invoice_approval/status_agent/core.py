import asyncio
from http import HTTPStatus
from typing import ClassVar
lazy from collections.abc import Mapping

import httpx2

from invoice_approval.reading.settings import ServiceSettings

ANSWER_SECONDS = 10.0
NOT_SIGNED_IN = (
    "The core service does not accept your sign-in. It may have expired. Sign in again."
)
NO_RIGHT = "You do not have the right to read invoices."
NO_CORE = "The core service does not answer. Try again later."
NOT_THE_CORE = "The core service did not answer as expected. Try again later."
NOT_SEARCHABLE = (
    "The core service cannot search for that. The name of a supplier or an invoice"
    " number can have at most 200 characters, and no control character inside,"
    " such as a tab or a line feed."
)
REFUSALS: dict[int, str] = {
    HTTPStatus.UNAUTHORIZED: NOT_SIGNED_IN,
    HTTPStatus.FORBIDDEN: NO_RIGHT,
    HTTPStatus.UNPROCESSABLE_CONTENT: NOT_SEARCHABLE,
    HTTPStatus.SERVICE_UNAVAILABLE: NO_CORE,
}


class NoAnswerError(Exception):
    pass


class CoreSettings(ServiceSettings):
    names: ClassVar = {"url": "CORE_URL", "key": "CORE_TOKEN"}
    example: ClassVar = "http://127.0.0.1:8000"

    url: str = example
    seconds: float = ANSWER_SECONDS


class Core:
    def __init__(self, settings: CoreSettings) -> None:
        self._settings = settings

    def get(self, path: str, arguments: Mapping[str, str]) -> bytes:
        try:
            status, body = asyncio.run(self._get(path, arguments))
        except TimeoutError, httpx2.HTTPError:
            raise NoAnswerError(NO_CORE) from None
        if status != HTTPStatus.OK:
            raise NoAnswerError(REFUSALS.get(status, NOT_THE_CORE))
        return body

    async def _get(self, path: str, arguments: Mapping[str, str]) -> tuple[int, bytes]:
        settings = self._settings
        token = settings.key.get_secret_value()
        async with (
            asyncio.timeout(settings.seconds),
            httpx2.AsyncClient(timeout=None, trust_env=False) as client,
        ):
            answer = await client.get(
                f"{settings.url}{path}",
                params=dict(arguments),
                headers={"Authorization": f"Bearer {token}"},
            )
            return answer.status_code, answer.content

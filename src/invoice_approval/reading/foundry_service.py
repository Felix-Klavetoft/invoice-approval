import asyncio
import re
from http import HTTPStatus
from ssl import SSLCertVerificationError
from typing import Any, ClassVar, Literal, NamedTuple

import httpx2
from pydantic import BaseModel, ValidationError

from invoice_approval.reading.foundry_answer import Analysis
from invoice_approval.reading.reader import NotReadError, WhyNotRead
from invoice_approval.reading.settings import ServiceSettings, is_this_computer
lazy from invoice_approval.reading.foundry_answer import AnsweredInvoice

ANALYZER = "prebuilt-invoice"
ANALYZE = f"/contentunderstanding/analyzers/{ANALYZER}:analyzeBinary"
API_VERSION = "2025-11-01"
KEY_HEADER = "Ocp-Apim-Subscription-Key"
MAX_ANSWER_BYTES = 20 * 1024 * 1024
MAX_SECONDS = 120.0
SECONDS_BETWEEN_TRIES = 1
WHOLE_SECONDS = re.compile(r"[0-9]{1,9}")

REFUSALS = {
    HTTPStatus.UNAUTHORIZED: WhyNotRead.FOUNDRY_KEY_REFUSED,
    HTTPStatus.FORBIDDEN: WhyNotRead.FOUNDRY_KEY_REFUSED,
    HTTPStatus.REQUEST_TIMEOUT: WhyNotRead.FOUNDRY_FAILED,
    HTTPStatus.CONTENT_TOO_LARGE: WhyNotRead.FOUNDRY_REFUSED_FILE,
}
FAULTS = {
    "ContentEmpty": WhyNotRead.FOUNDRY_REFUSED_FILE,
    "FailedToExtractPageCount": WhyNotRead.FOUNDRY_REFUSED_FILE,
    "InvalidContent": WhyNotRead.FOUNDRY_REFUSED_FILE,
    "InvalidContentLength": WhyNotRead.FOUNDRY_REFUSED_FILE,
    "UnsupportedContent": WhyNotRead.FOUNDRY_REFUSED_FILE,
    "OperationNotFound": WhyNotRead.FOUNDRY_FAILED,
}


class FoundrySettings(ServiceSettings):
    names: ClassVar = {"url": "READING_FOUNDRY_ENDPOINT", "key": "READING_FOUNDRY_KEY"}
    example: ClassVar = "https://made-up.services.ai.azure.com"

    seconds: float = MAX_SECONDS

    @property
    def is_here(self) -> bool:
        return is_this_computer(httpx2.URL(self.url).host)


class Problem(BaseModel):
    code: str | None = None
    innererror: Problem | None = None


class Refusal(BaseModel):
    error: Problem


class Operation(BaseModel):
    status: Literal["NotStarted", "Running", "Succeeded", "Failed", "Canceled"]
    result: Any = None
    error: Problem | None = None


class Answer(NamedTuple):
    status: int
    headers: httpx2.Headers
    body: bytes


class FoundryService:
    def __init__(self, settings: FoundrySettings) -> None:
        self._settings = settings

    def analyze(self, pdf: bytes) -> AnsweredInvoice:
        result = asyncio.run(self._analyze(pdf))
        try:
            [invoice] = Analysis.model_validate(result).contents
        except ValidationError:
            raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_NOT_IN_FORMAT) from None
        return invoice

    async def _analyze(self, pdf: bytes) -> object:
        settings = self._settings
        deadline = asyncio.get_running_loop().time() + settings.seconds
        try:
            async with (
                asyncio.timeout_at(deadline),
                httpx2.AsyncClient(
                    timeout=None,
                    trust_env=False,
                    headers={KEY_HEADER: settings.key.get_secret_value()},
                ) as client,
            ):
                return await Exchange(client, deadline).analyze(settings.url, pdf)
        except TimeoutError:
            raise NotReadError(WhyNotRead.FOUNDRY_SLOW) from None
        except httpx2.DecodingError:
            raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_UNKNOWN) from None
        except httpx2.HTTPError as error:
            raise NotReadError(_why_no_connection(error)) from None


class Exchange:
    def __init__(self, client: httpx2.AsyncClient, deadline: float) -> None:
        self._client = client
        self._deadline = deadline

    async def analyze(self, endpoint: str, pdf: bytes) -> object:
        address = httpx2.URL(f"{endpoint}{ANALYZE}?api-version={API_VERSION}")
        accepted = await self._send("POST", address, pdf)
        if accepted.status != HTTPStatus.ACCEPTED:
            raise NotReadError(_why_refused(accepted))
        result_address = _result_address(accepted.headers, address)
        while True:
            answer = await self._send("GET", result_address)
            if answer.status != HTTPStatus.OK:
                raise NotReadError(_why_refused(answer))
            try:
                operation = Operation.model_validate_json(answer.body)
            except ValidationError:
                raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_UNKNOWN) from None
            match operation.status:
                case "Succeeded":
                    return operation.result
                case "Failed" | "Canceled":
                    raise NotReadError(
                        _known_fault(operation.error) or WhyNotRead.FOUNDRY_FAILED,
                    )
                case "NotStarted" | "Running":
                    await self._wait(answer.headers, WhyNotRead.FOUNDRY_SLOW)

    async def _send(
        self,
        method: Literal["POST", "GET"],
        address: httpx2.URL,
        pdf: bytes | None = None,
    ) -> Answer:
        headers = {"Content-Type": "application/pdf"} if pdf else {}
        while True:
            body = bytearray()
            async with self._client.stream(
                method,
                address,
                content=pdf,
                headers=headers,
            ) as answer:
                async for piece in answer.aiter_bytes():
                    body += piece
                    if len(body) > MAX_ANSWER_BYTES:
                        raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_UNKNOWN)
            if answer.status_code != HTTPStatus.TOO_MANY_REQUESTS:
                return Answer(answer.status_code, answer.headers, bytes(body))
            await self._wait(answer.headers, WhyNotRead.FOUNDRY_BUSY)

    async def _wait(self, headers: httpx2.Headers, why_not: WhyNotRead) -> None:
        asked = headers.get("Retry-After", str(SECONDS_BETWEEN_TRIES))
        if not WHOLE_SECONDS.fullmatch(asked):
            raise NotReadError(why_not)
        seconds = max(int(asked), SECONDS_BETWEEN_TRIES)
        if asyncio.get_running_loop().time() + seconds >= self._deadline:
            raise NotReadError(why_not)
        await asyncio.sleep(seconds)


def _result_address(headers: httpx2.Headers, asked: httpx2.URL) -> httpx2.URL:
    try:
        address = httpx2.URL(headers.get("Operation-Location", ""))
    except httpx2.InvalidURL:
        raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_UNKNOWN) from None
    is_same_server = (address.scheme, address.host, address.port) == (
        asked.scheme,
        asked.host,
        asked.port,
    )
    if not is_same_server or address.userinfo:
        raise NotReadError(WhyNotRead.FOUNDRY_ANSWER_UNKNOWN)
    return address


def _why_no_connection(error: BaseException | None) -> WhyNotRead:
    while error:
        if isinstance(error, SSLCertVerificationError):
            return WhyNotRead.FOUNDRY_NOT_TRUSTED
        error = error.__cause__ or error.__context__
    return WhyNotRead.FOUNDRY_DOWN


def _why_refused(answer: Answer) -> WhyNotRead:
    if answer.status in REFUSALS:
        return REFUSALS[HTTPStatus(answer.status)]
    if answer.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return WhyNotRead.FOUNDRY_FAILED
    try:
        error = Refusal.model_validate_json(answer.body).error
    except ValidationError:
        return WhyNotRead.FOUNDRY_ANSWER_UNKNOWN
    return _known_fault(error) or WhyNotRead.FOUNDRY_REQUEST_REFUSED


def _known_fault(problem: Problem | None) -> WhyNotRead | None:
    while problem:
        if problem.code in FAULTS:
            return FAULTS[problem.code]
        problem = problem.innererror
    return None

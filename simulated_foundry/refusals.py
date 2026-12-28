from dataclasses import dataclass, field

from fastapi.responses import JSONResponse

lazy from simulated_foundry.page_text import Json

API_VERSION = "2025-11-01"
ANALYZER = "prebuilt-invoice"
ROOT = "/contentunderstanding"
RETRY_AFTER_SECONDS = 1


@dataclass(frozen=True)
class Refusal:
    status: int
    code: str
    message: str
    inner: Json | None = None
    headers: dict[str, str] = field(default_factory=dict[str, str])


class RefusedError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.message)
        self.refusal = refusal


def answer(refusal: Refusal) -> JSONResponse:
    error: Json = {"code": refusal.code, "message": refusal.message}
    if refusal.inner:
        error["innererror"] = refusal.inner
    headers = {"x-ms-error-code": refusal.code, **refusal.headers}
    return JSONResponse({"error": error}, refusal.status, headers)


def _invalid(code: str, message: str) -> Refusal:
    inner: Json = {"code": code, "message": message}
    return Refusal(400, "InvalidRequest", "Invalid request.", inner)


def _not_found(code: str, message: str) -> Refusal:
    inner: Json = {"code": code, "message": message}
    return Refusal(404, "NotFound", "Resource not found.", inner)


WRONG_KEY = Refusal(
    401,
    "401",
    "Access denied due to invalid subscription key or wrong API endpoint. Make sure "
    "to provide a valid key for an active subscription and use a correct regional API "
    "endpoint for your resource.",
)
TOO_MANY_REQUESTS = Refusal(
    429,
    "429",
    "Requests to the Content Understanding API have exceeded the call rate limit. "
    f"Please retry after {RETRY_AFTER_SECONDS} second.",
    headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
)
NO_VERSION = Refusal(
    400,
    "MissingApiVersionParameter",
    "The api-version query parameter (?api-version=) is required for all requests",
)
NO_SUCH_ANALYZER = _not_found("ModelNotFound", "The requested model was not found.")
NO_SUCH_OPERATION = _not_found(
    "OperationNotFound",
    "The requested operation wasn't found. The identifier is invalid or the operation "
    "is expired.",
)
NO_CONTENT = _invalid(
    "ContentEmpty",
    "No fields were extracted because the content is empty.",
)
NOT_A_PDF = _invalid(
    "FailedToExtractPageCount",
    "Failed to extract page count from input document.",
)
OPTION_NOT_SIMULATED = _invalid(
    "NotSimulated",
    "This simulation does not take range or processingLocation, and takes "
    "stringEncoding only with the value codePoint.",
)
FILE_NOT_SIMULATED = _invalid(
    "NotSimulated",
    "This simulation reads only the invoices in its sample folder, byte for byte as "
    "they are there.",
)
PATH_NOT_SIMULATED = _not_found(
    "NotSimulated",
    f"This simulation answers only POST {ROOT}/analyzers/{ANALYZER}:analyzeBinary and "
    f"GET {ROOT}/analyzerResults/<id>.",
)


def unsupported_version(sent: str) -> Refusal:
    return Refusal(
        400,
        "UnsupportedApiVersionValue",
        f"Unsupported api-version '{sent}'. "
        f"The supported api-versions are '{API_VERSION}'.",
    )

from collections import Counter
from dataclasses import dataclass

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
lazy from starlette.datastructures import QueryParams

from simulated_foundry.operations import Operations
from simulated_foundry.refusals import (
    ANALYZER,
    API_VERSION,
    NO_SUCH_ANALYZER,
    NO_VERSION,
    OPTION_NOT_SIMULATED,
    PATH_NOT_SIMULATED,
    ROOT,
    TOO_MANY_REQUESTS,
    WRONG_KEY,
    RefusedError,
    answer,
    unsupported_version,
)
lazy from simulated_foundry.contents import Contents

KEY = "simulated-key"
KEY_HEADER = "Ocp-Apim-Subscription-Key"
MAX_FILE_BYTES = 200_000_000


@dataclass(frozen=True)
class Behavior:
    running_polls: int = 1
    too_many_requests: int = 0
    fails: bool = False


class Gate:
    def __init__(self, too_many_requests: int) -> None:
        self._left = Counter({"POST": too_many_requests, "GET": too_many_requests})

    async def check(self, request: Request) -> None:
        if request.headers.get(KEY_HEADER) != KEY:
            raise RefusedError(WRONG_KEY)
        if self._left[request.method]:
            self._left[request.method] -= 1
            raise RefusedError(TOO_MANY_REQUESTS)
        version = request.query_params.get("api-version")
        if not version:
            raise RefusedError(NO_VERSION)
        if version != API_VERSION:
            raise RefusedError(unsupported_version(version))


def make_service(contents: Contents, behavior: Behavior) -> FastAPI:
    operations = Operations(contents, behavior.running_polls, behavior.fails)
    gate = Gate(behavior.too_many_requests)
    service = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        max_body_size=MAX_FILE_BYTES,
        redirect_slashes=False,
        dependencies=[Depends(gate.check)],
    )

    @service.post(f"{ROOT}/analyzers/{{analyzer}}:analyzeBinary")
    async def analyze_binary(analyzer: str, request: Request) -> JSONResponse:
        if analyzer != ANALYZER:
            raise RefusedError(NO_SUCH_ANALYZER)
        _check_options(request.query_params)
        operation = operations.start(await request.body())
        location = (
            f"{str(request.base_url).rstrip('/')}{ROOT}/analyzerResults/"
            f"{operation.id}?api-version={API_VERSION}"
        )
        return JSONResponse(operation.running(), 202, {"Operation-Location": location})

    @service.get(f"{ROOT}/analyzerResults/{{operation_id}}")
    async def get_result(operation_id: str) -> JSONResponse:
        return JSONResponse(operations.poll(operation_id))

    @service.exception_handler(RefusedError)
    async def refuse(_request: Request, error: RefusedError) -> JSONResponse:
        return answer(error.refusal)

    for no_route in (404, 405):
        service.add_exception_handler(no_route, _refuse_path)

    return service


def _check_options(options: QueryParams) -> None:
    if (
        "range" in options
        or "processingLocation" in options
        or options.get("stringEncoding", "codePoint") != "codePoint"
    ):
        raise RefusedError(OPTION_NOT_SIMULATED)


async def _refuse_path(_request: Request, _error: Exception) -> JSONResponse:
    return answer(PATH_NOT_SIMULATED)

from http import HTTPStatus
lazy from collections.abc import Awaitable, Callable

from fastapi.responses import PlainTextResponse
lazy from fastapi import Request, Response

HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; img-src data:;"
        " form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
NOT_FROM_THIS_PAGE = (
    "Nothing was done. This was not sent from this page, or somebody has signed in"
    " since the page was loaded. Go back, load the page again, see who is signed in"
    " and try once more."
)
ANOTHER_ADDRESS = "This program does not answer at this address."


def guard(port: int) -> Callable[..., Awaitable[Response]]:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    async def answer(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        host = request.headers.get("Host")
        origin = request.headers.get("Origin")
        if host not in hosts:
            response: Response = PlainTextResponse(
                ANOTHER_ADDRESS,
                HTTPStatus.MISDIRECTED_REQUEST,
            )
        elif request.method == "POST" and origin != f"http://{host}":
            response = PlainTextResponse(NOT_FROM_THIS_PAGE, HTTPStatus.FORBIDDEN)
        else:
            response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    return answer

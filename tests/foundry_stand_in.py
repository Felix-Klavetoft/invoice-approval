import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from socket import create_server
from threading import Thread
from time import monotonic, sleep
from types import MappingProxyType
from typing import Any, NamedTuple
lazy from collections.abc import Generator, Mapping
lazy from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from starlette.requests import Request
from starlette.responses import Response
lazy from starlette.types import ASGIApp, Receive, Scope, Send

RESULT = "/contentunderstanding/analyzerResults/1"


@contextmanager
def serve(service: ASGIApp, certificate: Path | None = None) -> Generator[str]:
    settings = uvicorn.Config(
        service,
        log_config=None,
        lifespan="off",
        ssl_certfile=certificate,
    )
    scheme = "https" if certificate else "http"
    server = uvicorn.Server(settings)
    with create_server(("127.0.0.1", 0)) as listener:
        thread = Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        while not server.started:
            sleep(0.01)
        try:
            yield f"{scheme}://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join()


def write_certificate(folder: Path) -> Path:
    key = generate_private_key(SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "made-up")])
    now = datetime.now(UTC)
    address = x509.IPAddress(ip_address("127.0.0.1"))
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([address]), critical=False)
        .sign(key, SHA256())
    )
    private = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    file = folder / "certificate.pem"
    file.write_bytes(private + certificate.public_bytes(Encoding.PEM))
    return file


class Reply(NamedTuple):
    status: int
    body: Any = ""
    headers: Mapping[str, str] = MappingProxyType({})


class Call(NamedTuple):
    method: str
    path: str
    headers: dict[str, str]
    at: float


def accepted(location: str = "{here}" + RESULT) -> Reply:
    return Reply(202, {"status": "Running"}, {"Operation-Location": location})


def operation(status: str, **more: object) -> Reply:
    return Reply(200, {"id": "1", "status": status, **more})


def refusal(status: int, code: str, inner: str | None = None) -> Reply:
    error: dict[str, Any] = {"code": code, "message": "made up"}
    if inner:
        error["innererror"] = {"code": inner}
    return Reply(status, {"error": error})


@dataclass
class FoundryStandIn:
    replies: list[Reply]
    calls: list[Call] = field(default_factory=list[Call])

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        await request.body()
        self.calls.append(
            Call(
                request.method,
                request.url.path,
                dict(request.headers),
                monotonic(),
            ),
        )
        reply = self.replies[min(len(self.calls), len(self.replies)) - 1]
        here = str(request.base_url).rstrip("/")
        body = reply.body if isinstance(reply.body, str) else json.dumps(reply.body)
        headers = {
            name: value.replace("{here}", here) for name, value in reply.headers.items()
        }
        await Response(body, reply.status, headers)(scope, receive, send)

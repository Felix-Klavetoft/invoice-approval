import json
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import override
from uuid import UUID, uuid4
lazy from collections.abc import Callable, Generator
lazy from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
lazy from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
lazy from fastapi import FastAPI

from invoice_approval.core_service import Mode, create_app
from invoice_approval.live_mode import APP_ID, TENANT_ID, live_token_check
from invoice_approval.local_issuer import USERS, claims_of, sign
from invoice_approval.local_mode import PUBLIC_KEY_FILE, local_token_check
from invoice_approval.sign_in import SignIn

type Claims = dict[str, object]

DELIVERY_KEY = uuid4().hex
KEY_ID = "microsoft-key"
TENANT = UUID("11111111-2222-4333-8444-555555555555")
APP = UUID("66666666-7777-4888-9999-aaaaaaaaaaaa")
ALICE = UUID("aaaaaaaa-1111-4111-8111-111111111111")
VERA = USERS["vera"].user_id
OMAR = USERS["omar"].user_id


def new_key(bits: int = 2048) -> RSAPrivateKey:
    return generate_private_key(public_exponent=65537, key_size=bits)


ISSUER_KEY = new_key()
MICROSOFT_KEY = new_key()


def private_pem(key: RSAPrivateKey) -> bytes:
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def public_pem(key: RSAPrivateKey) -> bytes:
    return key.public_key().public_bytes(
        Encoding.PEM,
        PublicFormat.SubjectPublicKeyInfo,
    )


def local_app(folder: Path, key: RSAPrivateKey = ISSUER_KEY) -> FastAPI:
    path = folder / "public.pem"
    path.write_bytes(public_pem(key))
    check = local_token_check({PUBLIC_KEY_FILE: str(path)})
    return create_app(Mode.LOCAL, SignIn(check, DELIVERY_KEY))


def local_token(user: str, folder: Path) -> str:
    path = folder / "private.pem"
    path.write_bytes(private_pem(ISSUER_KEY))
    return sign(claims_of(USERS[user]), path)


def with_token(app: FastAPI, token: str) -> TestClient:
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def with_delivery_key(app: FastAPI) -> TestClient:
    return TestClient(app, headers={"X-Delivery-Key": DELIVERY_KEY})


def live_app(keys_from: str) -> FastAPI:
    settings = {TENANT_ID: str(TENANT), APP_ID: str(APP)}
    check = live_token_check(settings, keys_from)
    return create_app(Mode.LIVE, SignIn(check, DELIVERY_KEY))


def live_claims() -> Claims:
    now = int(time.time())
    return {
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
        "aud": str(APP),
        "tid": str(TENANT),
        "oid": str(ALICE),
        "scp": "access_as_user",
        "roles": ["Invoices.Read"],
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
    }


def live_token(
    claims: Claims,
    key: RSAPrivateKey = MICROSOFT_KEY,
    key_id: str = KEY_ID,
) -> str:
    return jwt.encode(claims, key, "RS256", headers={"kid": key_id})


def published_key(key: RSAPrivateKey = MICROSOFT_KEY) -> dict[str, object]:
    public_key = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**public_key, "use": "sig", "kid": KEY_ID}


def published_keys() -> object:
    return {"keys": [published_key()]}


@contextmanager
def stand_in_for_microsoft(
    answer: Callable[[], object] = published_keys,
) -> Generator[str]:
    class KeysOfAStandIn(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != f"/{TENANT}/discovery/v2.0/keys":
                self.send_error(404)
                return
            body = json.dumps(answer()).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), KeysOfAStandIn) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()

import asyncio
import hmac
import json
import os
import sys
import time
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Event
from uuid import uuid4
lazy from collections.abc import Callable, Iterator
lazy from pathlib import Path

import jwt
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from jwt import InsecureKeyLengthWarning
lazy from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
lazy from fastapi import FastAPI

from invoice_approval import local_issuer
from invoice_approval.core_service import ROUTERS, open_transaction, start
from tests import callers
lazy from tests.callers import Claims

INVOICE = "/invoices/not-an-id"
LET_IN = 422
HOUR = 3600


class Service:
    def __init__(self, app: FastAPI, claims: Claims, key: RSAPrivateKey) -> None:
        self.app = app
        self.app.dependency_overrides[open_transaction] = lambda: None
        self.claims = claims
        self.key = key

    def ask(self, token: str) -> int:
        return callers.with_token(self.app, token).get(INVOICE).status_code

    def token(self, claims: Claims, key: RSAPrivateKey | None = None) -> str:
        return callers.live_token(claims, key or self.key)


@pytest.fixture
def local(tmp_path: Path) -> Service:
    now = int(time.time())
    claims = local_issuer.claims_of(local_issuer.USERS["omar"])
    times = {"iat": now, "nbf": now, "exp": now + HOUR}
    return Service(callers.local_app(tmp_path), claims | times, callers.ISSUER_KEY)


@pytest.fixture(scope="session")
def microsoft() -> Iterator[str]:
    with callers.stand_in_for_microsoft() as address:
        yield address


@pytest.fixture
def live(microsoft: str) -> Service:
    app = callers.live_app(microsoft)
    return Service(app, callers.live_claims(), callers.MICROSOFT_KEY)


@pytest.fixture(params=["local", "live"])
def either(request: pytest.FixtureRequest) -> Service:
    return request.getfixturevalue(request.param)


WRONG_CLAIMS: dict[str, Callable[[Claims], Claims]] = {
    "issuer": lambda claims: claims | {"iss": f"{claims['iss']}/"},
    "receiver": lambda claims: claims | {"aud": str(uuid4())},
    "several receivers": lambda claims: claims | {"aud": [claims["aud"], "other"]},
    "tenant": lambda claims: claims | {"tid": str(uuid4())},
    "expired": lambda claims: claims | {"exp": int(time.time()) - 61},
    "not valid yet": lambda claims: claims | {"nbf": int(time.time()) + HOUR},
    "issued later": lambda claims: claims | {"iat": int(time.time()) + HOUR},
    "user": lambda claims: claims | {"oid": "vera"},
}


@pytest.mark.parametrize("change", WRONG_CLAIMS.values(), ids=WRONG_CLAIMS)
def test_a_token_with_one_wrong_claim_is_refused(
    either: Service,
    change: Callable[[Claims], Claims],
) -> None:
    assert either.ask(either.token(either.claims)) == LET_IN
    assert either.ask(either.token(change(either.claims))) == 401


@pytest.mark.parametrize("claim", ["iss", "aud", "tid", "oid", "iat", "nbf", "exp"])
def test_a_token_without_a_claim_is_refused(either: Service, claim: str) -> None:
    left = {name: value for name, value in either.claims.items() if name != claim}

    assert either.ask(either.token(left)) == 401


def encoded(content: bytes) -> str:
    return urlsafe_b64encode(content).rstrip(b"=").decode()


def forged(claims: Claims, algorithm: str, secret: bytes) -> str:
    header = {"alg": algorithm, "typ": "JWT", "kid": callers.KEY_ID}
    parts = [encoded(json.dumps(part).encode()) for part in (header, claims)]
    signed = ".".join(parts)
    signature = hmac.digest(secret, signed.encode(), sha256) if secret else b""
    return f"{signed}.{encoded(signature)}"


def signed_with_sha512(service: Service) -> str:
    headers = {"kid": callers.KEY_ID}
    return jwt.encode(service.claims, service.key, "RS512", headers=headers)


def test_a_token_that_the_issuer_did_not_sign_is_refused(either: Service) -> None:
    public_key = callers.public_pem(either.key)
    header, _, signature = either.token(either.claims).split(".")
    more_rights = either.claims | {"roles": ["Invoices.ReadAll"]}
    _, changed, _ = either.token(more_rights).split(".")

    assert either.ask(either.token(either.claims)) == LET_IN
    assert either.ask(forged(either.claims, "none", b"")) == 401
    assert either.ask(forged(either.claims, "HS256", public_key)) == 401
    assert either.ask(forged(either.claims, "HS256", public_key.strip())) == 401
    assert either.ask(forged(either.claims, "RS256", public_key)) == 401
    assert either.ask(either.token(either.claims, callers.new_key())) == 401
    assert either.ask(signed_with_sha512(either)) == 401
    assert either.ask(f"{header}.{changed}.{signature}") == 401


@pytest.mark.parametrize(
    "change",
    [
        {"roles": []},
        {"roles": ["Orders.Load"]},
        {"roles": ["invoices.read"]},
        {"roles": ["Emails.HandIn"]},
        {"scp": ""},
        {"scp": "access_as_user_2 openid"},
    ],
    ids=str,
)
def test_a_person_without_the_right_is_refused(either: Service, change: Claims) -> None:
    assert either.ask(either.token(either.claims | change)) == 403


@pytest.mark.parametrize("claim", ["roles", "scp"])
def test_a_token_that_names_no_right_or_no_user_consent_gives_no_right(
    either: Service,
    claim: str,
) -> None:
    left = {name: value for name, value in either.claims.items() if name != claim}

    assert either.ask(either.token(left)) == 403


INVALID_CALLERS: dict[str, dict[str, str]] = {
    "nothing": {},
    "empty authorization": {"Authorization": ""},
    "no token": {"Authorization": "Bearer"},
    "no real token": {"Authorization": "Bearer a.b.c"},
    "the delivery key as a token": {"Authorization": f"Bearer {callers.DELIVERY_KEY}"},
    "a password": {"Authorization": "Basic dmVyYTp2ZXJh"},
    "an empty key": {"X-Delivery-Key": ""},
    "a part of the key": {"X-Delivery-Key": callers.DELIVERY_KEY[:-1]},
    "another key": {"X-Delivery-Key": "å" * 32},
}


def closed_routes(app: FastAPI) -> list[APIRoute]:
    [health] = [route for route in app.routes if isinstance(route, APIRoute)]
    assert health.path == "/healthz"
    routers = ROUTERS[app.state.mode]
    routes = [route for router in routers for route in router.routes]
    return [route for route in routes if isinstance(route, APIRoute)]


@pytest.mark.parametrize(
    ("caller", "body"),
    [*((caller, "{") for caller in INVALID_CALLERS), ("nothing", "{}")],
)
def test_every_route_but_the_health_check_is_closed_without_a_valid_caller(
    either: Service,
    caller: str,
    body: str,
) -> None:
    client = TestClient(either.app, headers={"Content-Type": "application/json"})
    headers = [
        (name.encode(), value.encode())
        for name, value in INVALID_CALLERS[caller].items()
    ]

    answers = {
        route.path: client.request(
            "".join(route.methods or ()),
            route.path.replace("{invoice_id}", str(uuid4())),
            headers=headers,
            content=body,
        )
        for route in closed_routes(either.app)
    }

    assert {"/emails", "/invoices/{invoice_id}"} <= answers.keys()
    assert {answer.status_code for answer in answers.values()} == {401}
    assert {answer.headers["WWW-Authenticate"] for answer in answers.values()} == {
        "Bearer",
    }
    assert len({answer.text for answer in answers.values()}) == 1


def test_the_delivery_key_opens_only_the_route_for_emails(either: Service) -> None:
    delivery = callers.with_delivery_key(either.app)

    assert delivery.post("/emails", content=b"{").status_code == 422
    assert delivery.get(INVOICE).status_code == 403


def test_the_delivery_key_does_not_load_orders(local: Service) -> None:
    delivery = callers.with_delivery_key(local.app)

    assert delivery.post("/suppliers", content=b"{").status_code == 403
    assert delivery.post("/purchase-orders", content=b"{").status_code == 403


def test_no_role_lets_a_person_hand_in_an_email(either: Service) -> None:
    roles = ["Invoices.Read", "Invoices.ReadAll", "Orders.Load", "Emails.HandIn"]
    token = either.token(either.claims | {"roles": roles})

    answer = callers.with_token(either.app, token).post("/emails", json={})

    assert answer.status_code == 403


@pytest.mark.parametrize(
    ("roles", "may_read", "may_decide"),
    [
        (["Invoices.Read"], True, False),
        (["Invoices.ReadAll", "Orders.Load"], True, False),
        (["Invoices.Approve"], False, False),
        (["Invoices.Read", "Invoices.Approve"], True, True),
        (["Invoices.ReadAll", "Invoices.Approve"], True, True),
    ],
    ids=str,
)
def test_deciding_about_an_invoice_needs_the_right_to_read_and_to_approve(
    either: Service,
    roles: list[str],
    *,
    may_read: bool,
    may_decide: bool,
) -> None:
    token = either.token(either.claims | {"roles": roles})
    person = callers.with_token(either.app, token)

    decisions = {
        person.post(f"{INVOICE}/{decision}", content=b"{").status_code
        for decision in ("corrections", "approvals", "rejections")
    }

    assert decisions == {422 if may_decide else 403}
    assert person.get(INVOICE).status_code == (422 if may_read else 403)
    assert person.get(f"{INVOICE}/file").status_code == (422 if may_read else 403)
    assert person.get(f"{INVOICE}/pages/1").status_code == (422 if may_read else 403)


@pytest.mark.parametrize(
    ("roles", "status"),
    [
        (["Invoices.Read", "Invoices.Approve", "Orders.Load"], 403),
        (["Invoices.ReadAll"], LET_IN),
    ],
    ids=str,
)
def test_files_that_were_not_accepted_are_for_people_who_see_every_invoice(
    either: Service,
    roles: list[str],
    status: int,
) -> None:
    person = callers.with_token(
        either.app,
        either.token(either.claims | {"roles": roles}),
    )

    answer = person.get("/attachments/not-accepted", params={"before": "not-an-id"})

    assert answer.status_code == status


def test_a_request_with_both_a_token_and_the_delivery_key_is_refused(
    either: Service,
) -> None:
    client = callers.with_token(either.app, either.token(either.claims))
    key = {"X-Delivery-Key": callers.DELIVERY_KEY}

    assert client.get(INVOICE, headers=key).status_code == 401
    assert client.post("/emails", json={}, headers=key).status_code == 401


def test_the_test_users_have_different_rights(local: Service, tmp_path: Path) -> None:
    vera, omar = (
        callers.with_token(local.app, callers.local_token(user, tmp_path))
        for user in ("vera", "omar")
    )

    assert vera.post("/suppliers", json={}).status_code == 422
    assert omar.post("/suppliers", json={}).status_code == 403
    assert vera.get(INVOICE).status_code == 422
    assert omar.get(INVOICE).status_code == 422


def test_a_token_is_refused_when_the_key_of_the_issuer_is_too_short(
    tmp_path: Path,
    local: Service,
) -> None:
    short = callers.new_key(1024)
    service = Service(callers.local_app(tmp_path, short), local.claims, short)

    with pytest.warns(InsecureKeyLengthWarning):
        token = service.token(service.claims)

    assert service.ask(token) == 401


def test_live_mode_refuses_the_test_issuer(live: Service, tmp_path: Path) -> None:
    token = callers.local_token("vera", tmp_path)

    assert live.ask(token) == 401
    assert live.ask(live.token(live.claims, callers.ISSUER_KEY)) == 401


def test_live_mode_has_only_the_routes_that_the_connectors_use(live: Service) -> None:
    client = callers.with_token(live.app, live.token(live.claims))

    assert client.get("/healthz").json() == {"status": "ok", "mode": "live"}
    assert client.post("/suppliers", json={}).status_code == 404
    assert client.post("/purchase-orders", json={}).status_code == 404


def test_live_mode_lets_no_token_in_when_the_keys_cannot_be_read() -> None:
    with callers.stand_in_for_microsoft() as address:
        gone = address
    app = callers.live_app(gone)
    client = callers.with_token(app, callers.live_token(callers.live_claims()))

    assert client.get(INVOICE).status_code == 503


class Clock:
    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        self.ahead = 0
        now = time.monotonic
        patch.setattr("time.monotonic", lambda: now() + self.ahead)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


KEY = callers.published_key()
UNUSABLE_ANSWERS: dict[str, object] = {
    "a list": [],
    "no key": {"keys": []},
    "only a key for encryption": {"keys": [KEY | {"use": "enc"}]},
    "only a key that is not RSA": {
        "keys": [
            {"kty": "OKP", "crv": "Ed25519", "x": "A" * 43}
            | {"use": "sig", "kid": callers.KEY_ID},
        ],
    },
    "only a key that is too short": {
        "keys": [callers.published_key(callers.new_key(1024))],
    },
    "a key with a list as its algorithm": {"keys": [KEY | {"alg": ["RS256"]}]},
}


@pytest.mark.parametrize("unusable", UNUSABLE_ANSWERS.values(), ids=UNUSABLE_ANSWERS)
def test_an_answer_without_a_usable_key_is_a_fault_and_not_a_wrong_token(
    unusable: object,
    clock: Clock,
) -> None:
    answers = [unusable]
    token = callers.live_token(callers.live_claims())
    with_unknown_key = callers.live_token(callers.live_claims(), key_id="unknown")

    with callers.stand_in_for_microsoft(lambda: answers[-1]) as address:
        service = Service(
            callers.live_app(address),
            callers.live_claims(),
            callers.MICROSOFT_KEY,
        )
        nothing_saved = service.ask(token)
        answers.append(callers.published_keys())
        clock.ahead += 31
        usable = service.ask(token), service.ask(with_unknown_key)
        answers.append(unusable)
        clock.ahead += 31
        saved = service.ask(with_unknown_key), service.ask(token)

    assert nothing_saved == 503
    assert usable == (LET_IN, 401)
    assert saved == (503, LET_IN)


def test_nobody_whose_key_is_saved_waits_for_a_slow_key_address(clock: Clock) -> None:
    reads: list[str] = []
    slow, go_on = Event(), Event()

    def answer() -> object:
        reads.append("read")
        if len(reads) == 1:
            return callers.published_keys()
        slow.set()
        go_on.wait(10)
        return []

    token = callers.live_token(callers.live_claims())
    with_unknown_key = callers.live_token(callers.live_claims(), key_id="unknown")

    with (
        callers.stand_in_for_microsoft(answer) as address,
        ThreadPoolExecutor() as pool,
    ):
        service = Service(
            callers.live_app(address),
            callers.live_claims(),
            callers.MICROSOFT_KEY,
        )
        assert service.ask(token) == LET_IN
        clock.ahead += 31
        first = pool.submit(service.ask, with_unknown_key)
        assert slow.wait(10)
        try:
            assert pool.submit(service.ask, token).result(timeout=3) == LET_IN
            assert pool.submit(service.ask, with_unknown_key).result(timeout=3) == 503
        finally:
            go_on.set()
        assert first.result() == 503
        assert service.ask(with_unknown_key) == 503
        assert len(reads) == 2
        clock.ahead += 6
        assert service.ask(with_unknown_key) == 503
        assert len(reads) == 3


def test_no_answer_and_no_log_line_repeats_what_the_caller_sent(
    either: Service,
    caplog: pytest.LogCaptureFixture,
) -> None:
    wrong_key = uuid4().hex
    expired = either.token(either.claims | {"exp": 1, "oid": f"{uuid4()}"})
    client = TestClient(either.app)

    by_key = client.get(INVOICE, headers={"X-Delivery-Key": wrong_key})
    by_token = client.get(INVOICE, headers={"Authorization": f"Bearer {expired}"})

    shown = caplog.text + by_key.text + by_token.text
    assert "ExpiredSignatureError" in shown
    assert wrong_key not in shown
    assert expired.split(".")[1] not in shown
    assert callers.DELIVERY_KEY not in shown


@pytest.fixture
def settings(tmp_path: Path) -> dict[str, str]:
    (tmp_path / "public.pem").write_bytes(callers.public_pem(callers.ISSUER_KEY))
    (tmp_path / "private.pem").write_bytes(callers.private_pem(callers.ISSUER_KEY))
    return {
        "CORE_MODE": "local",
        "DELIVERY_KEY": callers.DELIVERY_KEY,
        "TEST_ISSUER_PUBLIC_KEY_FILE": str(tmp_path / "public.pem"),
        "ENTRA_TENANT_ID": str(callers.TENANT),
        "ENTRA_APP_ID": str(callers.APP),
        "PGHOST": "127.0.0.1",
        "PGPORT": "1",
    }


def start_with(settings: dict[str, str], patch: pytest.MonkeyPatch) -> FastAPI:
    for name, value in settings.items():
        patch.setenv(name, value)
    return start()


@pytest.mark.parametrize("mode", ["local", "live"])
def test_the_service_starts_in_the_mode_that_is_chosen(
    settings: dict[str, str],
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = start_with(settings | {"CORE_MODE": mode}, monkeypatch)

    assert TestClient(app).get("/healthz").json() == {"status": "ok", "mode": mode}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"CORE_MODE": wrong}, "Set CORE_MODE to local or live")
        for wrong in ("", "Local", "LIVE", "lokal", "local ", "local,live", "test")
    ]
    + [
        ({"DELIVERY_KEY": ""}, "DELIVERY_KEY is missing"),
        ({"DELIVERY_KEY": "x" * 31}, "DELIVERY_KEY is shorter"),
        ({"TEST_ISSUER_PUBLIC_KEY_FILE": ""}, "PUBLIC_KEY_FILE is missing"),
        ({"TEST_ISSUER_PUBLIC_KEY_FILE": "gone.pem"}, "RSA public key"),
        ({"TEST_ISSUER_PUBLIC_KEY_FILE": "private.pem"}, "RSA public key"),
        ({"CORE_MODE": "live", "ENTRA_TENANT_ID": ""}, "ENTRA_TENANT_ID is missing"),
        ({"CORE_MODE": "live", "ENTRA_TENANT_ID": "common"}, "ENTRA_TENANT_ID is not"),
        ({"CORE_MODE": "live", "ENTRA_APP_ID": ""}, "ENTRA_APP_ID is missing"),
    ],
    ids=str,
)
def test_the_service_does_not_start_with_a_missing_or_wrong_setting(
    settings: dict[str, str],
    change: dict[str, str],
    reason: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit, match=reason):
        start_with(settings | change, monkeypatch)


def test_the_service_does_not_start_when_no_mode_is_chosen(
    settings: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del settings["CORE_MODE"]
    monkeypatch.delenv("CORE_MODE", raising=False)

    with pytest.raises(SystemExit, match="Set CORE_MODE to local or live"):
        start_with(settings, monkeypatch)


LOADED_BY_THE_SERVICE = """\
import sys
from invoice_approval.core_service import start
start()
print(*sorted(name for name in sys.modules if "invoice_approval.l" in name))
"""


async def modules_loaded_with(settings: dict[str, str]) -> str:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        LOADED_BY_THE_SERVICE,
        env=os.environ | settings,
        stdout=asyncio.subprocess.PIPE,
    )
    output, _ = await process.communicate()
    return output.decode().strip()


def test_live_mode_does_not_load_the_test_issuer_or_its_users(
    settings: dict[str, str],
) -> None:
    local = asyncio.run(modules_loaded_with(settings))
    live = asyncio.run(modules_loaded_with(settings | {"CORE_MODE": "live"}))

    assert local == "invoice_approval.local_mode"
    assert live == "invoice_approval.live_mode"

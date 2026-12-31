import time
from threading import Thread
lazy from collections.abc import Iterator
lazy from pathlib import Path

import pytest
import uvicorn
lazy import psycopg
lazy from fastapi import FastAPI
lazy from fastapi.testclient import TestClient

from integration.server import running_server
from invoice_approval.database import transaction
from tests import callers
lazy from integration.server import Server

LONGEST_WAIT_FOR_A_LOCK = "30s"


@pytest.fixture(scope="session")
def server() -> Iterator[Server]:
    with running_server() as server:
        yield server


@pytest.fixture(autouse=True)
def service_settings(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", str(server.port))
    monkeypatch.setenv("PGPASSWORD", server.service_password)
    monkeypatch.setenv("PGOPTIONS", f"-c lock_timeout={LONGEST_WAIT_FOR_A_LOCK}")
    monkeypatch.setenv("DELIVERY_KEY", callers.DELIVERY_KEY)


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return callers.local_app(tmp_path)


@pytest.fixture
def port(app: FastAPI) -> Iterator[int]:
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = Thread(target=server.run)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            message = "The service did not start."
            raise RuntimeError(message)
        time.sleep(0.01)
    [listener] = server.servers[0].sockets
    yield listener.getsockname()[1]
    server.should_exit = True
    thread.join()


@pytest.fixture
def delivery(app: FastAPI) -> TestClient:
    return callers.with_delivery_key(app)


@pytest.fixture
def vera(app: FastAPI, tmp_path: Path) -> TestClient:
    return callers.with_token(app, callers.local_token("vera", tmp_path))


@pytest.fixture
def omar(app: FastAPI, tmp_path: Path) -> TestClient:
    return callers.with_token(app, callers.local_token("omar", tmp_path))


@pytest.fixture
def service() -> Iterator[psycopg.Connection]:
    with transaction("test caller") as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def admin(server: Server) -> Iterator[psycopg.Connection]:
    with server.connect_as_admin() as connection:
        connection.execute("SET search_path = invoicing")
        yield connection
        connection.rollback()

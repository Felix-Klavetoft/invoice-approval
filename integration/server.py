import asyncio
import os
import re
import secrets
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
lazy from collections.abc import Generator

import psycopg

from invoice_approval.database import DATABASE, ROLE

ROOT = Path(__file__).parents[1]
[IMAGE] = re.findall(r"image: (\S+)", (ROOT / "compose.yaml").read_text())
PROGRAM = os.environ.get("INTEGRATION_CONTAINER_PROGRAM", "podman")
START_SECONDS = 60
PULL_ATTEMPTS = 3


def containers(*arguments: str, **variables: str) -> str:
    async def finish() -> tuple[int | None, str]:
        process = await asyncio.create_subprocess_exec(
            PROGRAM,
            *arguments,
            env=os.environ | variables,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output, _ = await process.communicate()
        return process.returncode, output.decode()

    code, output = asyncio.run(finish())
    if code != 0:
        message = f"{PROGRAM} {arguments[0]} ended with {code}: {output}"
        raise RuntimeError(message)
    return output


def pull_image() -> None:
    for attempt in range(1, PULL_ATTEMPTS + 1):
        try:
            containers("pull", "--quiet", IMAGE)
        except RuntimeError:
            if attempt == PULL_ATTEMPTS:
                raise
            time.sleep(5 * attempt)
        else:
            return


class Server:
    def __init__(self, database_files: Path, suffix: str) -> None:
        name = os.environ.get(
            "INTEGRATION_CONTAINER",
            f"invoice-approval-{os.getpid()}",
        )
        self.container = f"{name}{suffix}"
        self.database_files = database_files
        self.admin_password = secrets.token_hex(16)
        self.service_password = secrets.token_hex(16)
        self.port = 0

    def create(self) -> None:
        pull_image()
        containers(
            "create",
            f"--name={self.container}",
            "--publish=127.0.0.1::5432",
            "--memory=512m",
            f"--volume={self.database_files}:/docker-entrypoint-initdb.d:ro",
            f"--env=POSTGRES_DB={DATABASE}",
            "--env=POSTGRES_PASSWORD",
            "--env=CORE_SERVICE_PASSWORD",
            IMAGE,
            POSTGRES_PASSWORD=self.admin_password,
            CORE_SERVICE_PASSWORD=self.service_password,
        )

    def start(self) -> None:
        containers("start", self.container)
        address = containers("port", self.container, "5432/tcp")
        self.port = int(address.rpartition(":")[2])
        self.wait_until_it_answers()

    def wait_until_it_answers(self) -> None:
        deadline = time.monotonic() + START_SECONDS
        while True:
            try:
                self.connect_as_admin().close()
            except psycopg.OperationalError as error:
                state = containers(
                    "inspect",
                    "--format={{.State.Status}}",
                    self.container,
                )
                if state.strip() != "running" or time.monotonic() > deadline:
                    message = f"{error}\n{containers('logs', self.container)}"
                    raise RuntimeError(message) from error
                time.sleep(0.2)
            else:
                return

    def connect_as_admin(self) -> psycopg.Connection:
        return self.connect("postgres", self.admin_password)

    def connect_as_service(self) -> psycopg.Connection:
        return self.connect(ROLE, self.service_password)

    def connect(self, user: str, password: str) -> psycopg.Connection:
        return psycopg.connect(
            host="127.0.0.1",
            port=self.port,
            dbname=DATABASE,
            user=user,
            password=password,
            connect_timeout=5,
        )

    def remove(self) -> None:
        containers("rm", "--force", "--volumes", self.container)


@contextmanager
def running_server(
    database_files: Path = ROOT / "database",
    suffix: str = "",
) -> Generator[Server]:
    server = Server(database_files, suffix)
    server.create()
    try:
        server.start()
        yield server
    finally:
        server.remove()

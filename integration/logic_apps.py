import asyncio
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from base64 import b64encode
from contextlib import contextmanager
from pathlib import Path
from shutil import copytree
from typing import Any
lazy from collections.abc import Callable, Generator

import httpx2

PROJECT = Path(__file__).parents[1] / "microsoft" / "flow" / "local"
WORKFLOW = "deliver-email"
TRIGGER = "When_a_simulated_email_arrives"
HAND_IN = "Hand_in_the_email"
MANAGEMENT = "runtime/webhooks/workflow/api/management/workflows"
VERSION = {"api-version": "2022-05-01"}
LOCAL = "127.0.0.1"
CLOSED_ADDRESS = f"http://{LOCAL}:9"
STORAGE_ACCOUNT = "devstoreaccount1"
START_SECONDS = 120
RUN_SECONDS = 60
STOP_SECONDS = 10

type Json = dict[str, Any]


def free_ports(count: int) -> list[int]:
    listeners = [socket.create_server((LOCAL, 0)) for _ in range(count)]
    ports = [listener.getsockname()[1] for listener in listeners]
    for listener in listeners:
        listener.close()
    return ports


def until[Answer](
    read: Callable[[], Answer | None],
    seconds: float,
    problem: Callable[[], str],
) -> Answer:
    deadline = time.monotonic() + seconds
    while (answer := read()) is None:
        if time.monotonic() > deadline:
            raise TimeoutError(problem())
        time.sleep(0.2)
    return answer


class Programs:
    def __init__(self, tools: Path, work: Path, runner: asyncio.Runner) -> None:
        self.tools = tools
        self.work = work
        self.runner = runner
        self.started: list[asyncio.subprocess.Process] = []

    def start(
        self,
        name: str,
        folder: Path,
        *command: str | Path,
        **settings: str,
    ) -> None:
        environment = {
            "PATH": f"{self.tools / 'node' / 'bin'}:/usr/bin:/bin",
            "HOME": str(self.tools / "home"),
            "TMPDIR": str(self.work),
            "LANG": "C.UTF-8",
        }
        with self.log(name).open("wb") as log:
            starting = asyncio.create_subprocess_exec(
                *command,
                cwd=folder,
                env=environment | settings,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            self.started.append(self.runner.run(starting))

    def log(self, name: str) -> Path:
        return self.work / f"{name}.log"

    def stop(self) -> None:
        if sys.platform == "win32":
            return
        for process in reversed(self.started):
            for sent in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(process.pid, sent)
                    self.runner.run(asyncio.wait_for(process.wait(), STOP_SECONDS))
                except ProcessLookupError, TimeoutError:
                    continue


class Workflow:
    def __init__(
        self,
        client: httpx2.Client,
        flow_port: int,
        core_port: int,
        log: Path,
    ) -> None:
        self.client = client
        self.core_port = core_port
        self.log = log
        self.management = f"http://{LOCAL}:{flow_port}/{MANAGEMENT}/{WORKFLOW}"
        self.trigger = until(self.address_of_trigger, START_SECONDS, log.read_text)

    def address_of_trigger(self) -> str | None:
        address = f"{self.management}/triggers/{TRIGGER}/listCallbackUrl"
        try:
            answer = self.client.post(address, params=VERSION)
        except httpx2.TransportError:
            return None
        return answer.json()["value"] if answer.is_success else None

    def send(self, email: Json) -> str:
        answer = self.client.post(self.trigger, json=email).raise_for_status()
        return answer.headers["x-ms-workflow-run-id"]

    def read(self, path: str) -> Json:
        answer = self.client.get(f"{self.management}/runs/{path}", params=VERSION)
        return answer.raise_for_status().json()["properties"]

    def finished(self, run_id: str) -> str:
        def status() -> str | None:
            now = self.read(run_id)["status"]
            return None if now in {"Running", "Waiting"} else now

        return until(status, RUN_SECONDS, lambda: str(self.read(run_id)))

    def hand_in(self, run_id: str) -> Json:
        return self.read(f"{run_id}/actions/{HAND_IN}")

    def failed_tries(self, run_id: str, count: int) -> list[str]:
        def codes() -> list[str] | None:
            answer = self.client.get(
                f"{self.management}/runs/{run_id}/actions",
                params=VERSION,
            )
            tries = [
                failed["code"]
                for action in answer.raise_for_status().json()["value"]
                if action["name"] == HAND_IN
                for failed in action["properties"].get("retryHistory", [])
            ]
            return tries if len(tries) >= count else None

        return until(codes, RUN_SECONDS, lambda: str(self.read(run_id)))

    def answer(self, run_id: str) -> Json:
        link = self.hand_in(run_id)["outputsLink"]["uri"]
        return self.client.get(link).raise_for_status().json()


def azurite_answers(client: httpx2.Client, port: int) -> bool | None:
    try:
        client.get(f"http://{LOCAL}:{port}")
    except httpx2.TransportError:
        return None
    return True


@contextmanager
def running_workflow(
    tools: Path,
    work: Path,
    delivery_key: str,
) -> Generator[Workflow]:
    project = work / "project"
    copytree(PROJECT, project)
    flow_port, core_port, *storage_ports = free_ports(5)
    blob, queue, table = map(str, storage_ports)
    storage_key = b64encode(secrets.token_bytes(32)).decode()
    storage = {
        "DefaultEndpointsProtocol": "http",
        "AccountName": STORAGE_ACCOUNT,
        "AccountKey": storage_key,
        "BlobEndpoint": f"http://{LOCAL}:{blob}/{STORAGE_ACCOUNT}",
        "QueueEndpoint": f"http://{LOCAL}:{queue}/{STORAGE_ACCOUNT}",
        "TableEndpoint": f"http://{LOCAL}:{table}/{STORAGE_ACCOUNT}",
    }
    with (
        asyncio.Runner() as runner,
        httpx2.Client(trust_env=False, timeout=30) as client,
    ):
        programs = Programs(tools, work, runner)
        try:
            programs.start(
                "azurite",
                work,
                tools / "node" / "bin" / "node",
                tools / "app/node_modules/azurite/dist/src/azurite.js",
                "--disableTelemetry",
                *("--location", work / "storage"),
                *("--blobHost", LOCAL, "--blobPort", blob),
                *("--queueHost", LOCAL, "--queuePort", queue),
                *("--tableHost", LOCAL, "--tablePort", table),
                AZURITE_ACCOUNTS=f"{STORAGE_ACCOUNT}:{storage_key}",
            )
            until(
                lambda: azurite_answers(client, int(table)),
                START_SECONDS,
                programs.log("azurite").read_text,
            )
            programs.start(
                "flow",
                project,
                tools / "tools" / "func",
                *("start", "--offline"),
                *("--address", LOCAL, "--port", str(flow_port)),
                FUNCTIONS_CORE_TOOLS_TELEMETRY_OPTOUT="1",
                HTTPS_PROXY=CLOSED_ADDRESS,
                APP_KIND="workflowapp",
                FUNCTIONS_WORKER_RUNTIME="node",
                AzureWebJobsStorage=";".join(
                    f"{name}={value}" for name, value in storage.items()
                ),
                CORE_ADDRESS=f"http://{LOCAL}:{core_port}",
                DELIVERY_KEY=delivery_key,
            )
            yield Workflow(client, flow_port, core_port, programs.log("flow"))
        finally:
            programs.stop()

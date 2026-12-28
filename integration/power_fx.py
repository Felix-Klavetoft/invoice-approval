import asyncio
import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any
lazy from collections.abc import Generator

ROOT = Path(__file__).parents[1]
WORK = ROOT / "microsoft" / "connectors" / "work.swagger.json"
ANSWER_SECONDS = 60
STOP_SECONDS = 10
LONGEST_LINE = 4_000_000

type Json = Any


class PowerFx:
    def __init__(
        self,
        runner: asyncio.Runner,
        formulas: asyncio.StreamWriter,
        answers: asyncio.StreamReader,
    ) -> None:
        self._runner = runner
        self._formulas = formulas
        self._answers = answers
        self.operations: list[str] = runner.run(self._read())

    def value(self, formula: str) -> Json:
        return self._ask(formula, "value")

    def error(self, formula: str) -> str:
        return self._ask(formula, "error")

    def host_calls(self, formula: str) -> list[str]:
        return self._ask(formula, "value", "host")

    def hold(self, path: str) -> None:
        self._ask({"hold": path}, "value")

    def release(self) -> list[str]:
        return self._ask({"release": True}, "value", "host")

    def name_formula(self, name: str, formula: str) -> None:
        self._ask({"name": name, "formula": formula}, "value")

    def make_variable(self, name: str, like: str) -> None:
        self._ask({"name": name, "like": like}, "value")

    def _ask(self, question: Json, kind: str, part: str | None = None) -> Json:
        answer = self._runner.run(self._send(question))
        if kind not in answer:
            message = f"{question} gave no {kind}: {answer}"
            raise ValueError(message)
        return answer[part or kind]

    async def _send(self, question: Json) -> Json:
        self._formulas.write(f"{json.dumps(question)}\n".encode())
        await self._formulas.drain()
        return await self._read()

    async def _read(self) -> Json:
        async with asyncio.timeout(ANSWER_SECONDS):
            line = await self._answers.readline()
        if not line:
            message = "The program stopped. What it wrote is above."
            raise RuntimeError(message)
        return json.loads(line)


@contextmanager
def running_power_fx(tools: Path, address: str, token: str) -> Generator[PowerFx]:
    with asyncio.Runner() as runner:
        process = runner.run(
            asyncio.create_subprocess_exec(
                tools / "dotnet" / "dotnet",
                tools / "program" / "RunFormulas.dll",
                WORK,
                address,
                env={
                    "HOME": str(tools / "home"),
                    "TMPDIR": str(tools / "tmp"),
                    "LANG": "C.UTF-8",
                    "CORE_TOKEN": token,
                },
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                limit=LONGEST_LINE,
            ),
        )
        try:
            if process.stdin is None or process.stdout is None:
                message = "The program has no pipes."
                raise RuntimeError(message)
            yield PowerFx(runner, process.stdin, process.stdout)
        finally:
            process.kill()
            runner.run(asyncio.wait_for(process.wait(), STOP_SECONDS))

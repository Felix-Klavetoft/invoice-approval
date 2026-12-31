import asyncio
import os
import subprocess
import sys
lazy from pathlib import Path

import pytest

EXPORT_OF_ONE = """
from invoice_approval import export

names = iter(["one.json", None])
export.export_next = lambda _: next(names)
export.main(["."])
"""
REPORT_OF_ONE = """
from pathlib import Path
from invoice_approval.sample_invoices.reading_report import __main__ as program

program.connect = lambda *_: print("connected", flush=True)
program.main(["samples", "report.md"])
"""


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pipe without a reader")
@pytest.mark.parametrize("buffering", [[], ["-u"]], ids=["buffered", "unbuffered"])
@pytest.mark.parametrize(
    "program",
    [
        ["-m", "invoice_approval.sample_invoices", "new", "--count=1", "--seed=1"],
        ["-m", "invoice_approval.status_agent.copilot_studio", "new"],
        ["-c", EXPORT_OF_ONE],
        ["-c", REPORT_OF_ONE],
    ],
    ids=["sample invoices", "copilot studio", "export", "reading report"],
)
def test_a_command_whose_output_nothing_reads_ends_with_one_line(
    program: list[str],
    buffering: list[str],
    tmp_path: Path,
) -> None:
    async def finish(output: int) -> tuple[int | None, bytes]:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *buffering,
            *program,
            cwd=tmp_path,
            stdout=output,
            stderr=subprocess.PIPE,
        )
        _, errors = await process.communicate()
        return process.returncode, errors

    reader, output = os.pipe()
    os.close(reader)
    try:
        code, errors = asyncio.run(finish(output))
    finally:
        os.close(output)

    assert errors == b"Stopped. Nothing reads the output any more.\n"
    assert code == 1

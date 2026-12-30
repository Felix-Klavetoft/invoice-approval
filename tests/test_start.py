import os
import socket
import subprocess
import sys
from contextlib import suppress
from shutil import copy, copytree
lazy from pathlib import Path

import pytest

STUBS = {
    "docker": 'if [ "$2" = up ]; then exit "$DATABASE_FAILS"; fi',
    "uv": """case "$*" in
	*sample_invoices*)
		mkdir samples.unfinished
		echo '[{"number": "S-1"}]' > samples.unfinished/suppliers.json
		;;
	*uvicorn*)
		echo "Uvicorn running"
		exec sleep 30
		;;
esac""",
    "curl": """case "$*" in
	*--output*) ;;
	*) echo '{"detail": "Order PO-1 already has line 3."}' ;;
esac
exit 22""",
}


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
def test_a_taken_port_ends_the_start_before_anything_is_started(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    copy("scripts/start.sh", tmp_path / "scripts")

    with socket.socket() as other_program:
        other_program.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with suppress(OSError):
            other_program.bind(("127.0.0.1", 8010))
            other_program.listen()
        answer = subprocess.run(
            ["/bin/bash", "scripts/start.sh"],
            cwd=tmp_path,
            capture_output=True,
            check=False,
            text=True,
        )

    assert answer.returncode == 1
    assert "8010" in answer.stderr
    assert "Ready" not in answer.stdout
    assert [path.name for path in tmp_path.iterdir()] == ["scripts"]


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
@pytest.mark.parametrize(
    ("database_fails", "messages"),
    [
        ("1", ["write another port as PGPORT in .env"]),
        (
            "0",
            [
                "one of the suppliers was not loaded.",
                "Order PO-1 already has line 3.",
                "from other settings or other sample invoices",
            ],
        ),
    ],
)
def test_a_start_that_fails_says_why_and_what_to_do(
    database_fails: str,
    messages: list[str],
    tmp_path: Path,
) -> None:
    copytree("scripts", tmp_path / "scripts")
    start = tmp_path / "scripts" / "start.sh"
    start.write_text(start.read_text().replace("in 8000 8010 8020", "in 1 2 3"))
    (tmp_path / "bin").mkdir()
    for name, script in STUBS.items():
        (tmp_path / "bin" / name).write_text(f"#!/bin/bash\n{script}\n")
        (tmp_path / "bin" / name).chmod(0o755)

    answer = subprocess.run(
        ["/bin/bash", "scripts/start.sh"],
        cwd=tmp_path,
        env=os.environ
        | {
            "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
            "DATABASE_FAILS": database_fails,
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert answer.returncode == 1
    for message in messages:
        assert message in answer.stderr

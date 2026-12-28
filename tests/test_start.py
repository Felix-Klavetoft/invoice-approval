import socket
import subprocess
import sys
from contextlib import suppress
from shutil import copy
lazy from pathlib import Path

import pytest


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

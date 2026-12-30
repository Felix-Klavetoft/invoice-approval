import subprocess
import sys
lazy from pathlib import Path

import pytest

CURL = """#!/bin/bash
while [ $# -gt 1 ]; do
	[ "$1" != --output ] || printf '%s' "$DOWNLOADED" > "$2"
	shift
done
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the scripts need macOS or Linux")
@pytest.mark.parametrize(
    ("script", "downloads"),
    [
        ("trials/logic-apps/install.sh", "downloads/*"),
        ("integration/power-fx/install.sh", "dotnet-sdk.tar.gz"),
    ],
)
def test_a_download_that_was_cut_off_is_fetched_again(
    script: str,
    downloads: str,
    tmp_path: Path,
) -> None:
    programs, work = tmp_path / "bin", tmp_path / "work"
    programs.mkdir()
    (programs / "curl").write_text(CURL)
    (programs / "curl").chmod(0o755)

    def run(downloaded: str) -> set[str]:
        answer = subprocess.run(
            ["/bin/bash", "-c", '"$SCRIPT" "$WORK"'],
            env={
                "PATH": f"{programs}:/usr/bin:/bin",
                "DOWNLOADED": downloaded,
                "SCRIPT": script,
                "WORK": str(work),
            },
            capture_output=True,
            check=False,
        )
        assert answer.returncode != 0
        return {path.read_text() for path in work.glob(downloads)}

    assert run("the first half") == {"the first half"}
    assert run("the whole file") == {"the whole file"}

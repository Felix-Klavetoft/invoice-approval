import subprocess
import sys
from shutil import copy
lazy from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="make-settings.sh needs macOS or Linux",
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    copy("scripts/make-settings.sh", tmp_path / "scripts")
    return tmp_path


def make_settings(folder: Path) -> int:
    return subprocess.run(
        ["/bin/bash", "scripts/make-settings.sh"],
        cwd=folder,
        check=False,
    ).returncode


def settings_in(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): path.read_text()
        for path in folder.rglob("*")
        if path.is_file() and path.parent.name != "scripts"
    }


def test_a_second_run_keeps_the_passwords_and_keys(folder: Path) -> None:
    assert make_settings(folder) == 0
    made = settings_in(folder)

    assert make_settings(folder) == 0

    assert set(made) == {
        ".env",
        ".env.admin",
        ".env.delivery",
        "test-issuer/private.pem",
        "test-issuer/public.pem",
    }
    assert settings_in(folder) == made


def test_only_you_can_read_the_passwords_and_keys(folder: Path) -> None:
    make_settings(folder)

    for name in settings_in(folder):
        assert (folder / name).stat().st_mode & 0o077 == 0


def test_nothing_is_made_when_some_settings_are_missing(folder: Path) -> None:
    make_settings(folder)
    (folder / ".env.admin").unlink()
    left = settings_in(folder)

    assert make_settings(folder) == 1

    assert settings_in(folder) == left

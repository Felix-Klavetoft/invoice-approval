import errno
import os
from contextlib import contextmanager
from secrets import token_hex
lazy from collections.abc import Generator
lazy from pathlib import Path

OWNER_ONLY = 0o600


def write_new(path: Path, content: bytes) -> None:
    with whole_file(path.parent, content) as own:
        try:
            path.hardlink_to(own)
        except OSError as error:
            fault = error.strerror
            if error.errno not in {errno.EEXIST, errno.ENAMETOOLONG}:
                fault = f"{fault}. A new e-mail needs a disk with hard links"
            raise OSError(error.errno, fault, str(path)) from None


def write_over(path: Path, content: bytes) -> None:
    with whole_file(path.parent, content) as own:
        own.replace(path)


@contextmanager
def whole_file(folder: Path, content: bytes) -> Generator[Path]:
    own = folder / f"{token_hex(16)}.unfinished"
    try:
        own.touch(mode=OWNER_ONLY, exist_ok=False)
        with own.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        yield own
    finally:
        own.unlink(missing_ok=True)

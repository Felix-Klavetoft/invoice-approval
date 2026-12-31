lazy from pathlib import Path


def as_an_os_error_shows(path: Path) -> str:
    return repr(str(path))[1:-1]

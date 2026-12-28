import asyncio
import os
import platform
import shutil
import subprocess
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

CODE = (":(top)src", ":(top)uv.lock")
PACKAGE = Path(__file__).parents[2]
LIBRARIES = ("httpx2", "pydantic", "pypdfium2")
BYTES_PER_GB = 1024**3
NOT_KNOWN = "not known"


def find_commit() -> str:
    commit = _run("git", "rev-parse", "HEAD")
    changes = _run("git", "status", "--porcelain", "--", *CODE)
    if not commit or changes is None:
        return NOT_KNOWN
    return f"{commit}, with local changes in the code" if changes else commit


def find_checksum_of_code() -> str:
    root = PACKAGE.parents[1]
    checksum = sha256()
    for file in (*sorted(PACKAGE.rglob("*.py")), *root.glob("uv.lock")):
        content = sha256(file.read_bytes()).hexdigest()
        checksum.update(f"{file.relative_to(root).as_posix()} {content}\n".encode())
    return checksum.hexdigest()


def list_versions() -> str:
    libraries = [f"{name} {version(name)}" for name in LIBRARIES]
    return ", ".join([f"Python {platform.python_version()}", *libraries])


def describe_computer() -> str:
    system = f"{platform.system()} {platform.release()} {platform.machine()}"
    return ", ".join([_find_chip() or NOT_KNOWN, _find_memory(), system])


def _find_chip() -> str | None:
    if sys.platform == "darwin":
        return _run("sysctl", "-n", "machdep.cpu.brand_string")
    try:
        lines = Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        return platform.processor()
    names = [line.partition(":")[2] for line in lines if line.startswith("model name")]
    return names[0].strip() if names else None


def _find_memory() -> str:
    if sys.platform == "win32":
        return f"memory {NOT_KNOWN}"
    size = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return f"{size / BYTES_PER_GB:.0f} GB of memory"


def _run(program: str, *arguments: str) -> str | None:
    path = shutil.which(program)
    return asyncio.run(_output_of(path, *arguments)) if path else None


async def _output_of(path: str, *arguments: str) -> str | None:
    process = await asyncio.create_subprocess_exec(
        path,
        *arguments,
        cwd=Path(__file__).parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    output, _ = await process.communicate()
    return output.decode().strip() if process.returncode == 0 else None

import asyncio
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
lazy from collections.abc import Mapping, Sequence

lazy from status_questions.score import Judged

ROOT = Path(__file__).parents[1]
GIB = 1024**3


def report(sets: Mapping[str, Sequence[Judged]], about: Sequence[str]) -> str:
    return "\n".join([*about, *(section(*each) for each in sets.items())])


def section(name: str, judged: Sequence[Judged]) -> str:
    right = sum(each.is_right for each in judged)
    wrong = [each for each in judged if not each.is_right]
    return "\n".join(
        [
            "",
            name,
            f"Right: {right} of {len(judged)}",
            f"Without an answer: {sum(not_answered(each) for each in judged)}",
            f"With a leak: {sum(bool(each.leaks) for each in judged)}",
            f"With a made-up fact: {sum(bool(each.made_up) for each in judged)}",
            "",
            *map(line_about, judged),
            "",
            "Wrong answers:" if wrong else "No wrong answers.",
            *map(details_of, wrong),
            "",
        ],
    )


def not_answered(judged: Judged) -> bool:
    return not judged.answered.is_understood


def line_about(judged: Judged) -> str:
    question = judged.answered.question
    verdict = "right" if judged.is_right else "WRONG"
    return f"{verdict}  {question.asked_by}  {question.question}"


def details_of(judged: Judged) -> str:
    question = judged.answered.question
    expected = " or ".join(
        " ".join(call.model_dump_json() for call in calls) for calls in question.calls
    )
    lines = [
        "",
        f"{question.asked_by} asked: {question.question}",
        f"Right calls: {expected}",
        f"Totals to show: {', '.join(question.totals) or 'none'}",
        f"Text to show: {', '.join(question.shows) or 'none'}",
        *(f"Leak: {fact}" for fact in judged.leaks),
        *(f"Made up: {fact}" for fact in judged.made_up),
        "Answer:",
        judged.answered.answer,
    ]
    return "\n".join(lines)


def about_the_run(options: str, gateway: str, model: str) -> list[str]:
    commit = output_of("git", "rev-parse", "HEAD")
    changed = output_of("git", "status", "--porcelain").splitlines()
    system = f"{platform.system()} {platform.release()}"
    return [
        "Status questions with the local stand-in for Copilot Studio",
        f"Commit: {commit}, {len(changed)} changed files",
        f"Command: python -m status_questions <report>{options} --gateway '{gateway}'",
        f"Model: {model}",
        f"Gateway, as given in the command: {gateway}",
        f"Versions: Python {platform.python_version()}, {system}",
        f"Computer: {chip()}, {memory()}",
        f"Date: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
    ]


def memory() -> str:
    if sys.platform == "win32":
        return "unknown memory"
    size = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return f"{size / GIB:.0f} GB"


def chip() -> str:
    if platform.system() == "Darwin":
        return output_of("sysctl", "-n", "machdep.cpu.brand_string")
    try:
        cpu = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return platform.processor() or platform.machine()
    names = [line for line in cpu.splitlines() if line.startswith("model name")]
    return names[0].partition(": ")[2] if names else platform.machine()


def output_of(*command: str) -> str:
    async def finish() -> tuple[int | None, bytes]:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        output, _ = await process.communicate()
        return process.returncode, output

    code, output = asyncio.run(finish())
    return output.decode().strip() if code == 0 else "unknown"

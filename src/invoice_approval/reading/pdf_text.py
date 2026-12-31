import os
import re
import signal
import sys
import time
import zlib
from base64 import a85decode
from contextlib import contextmanager
from importlib import import_module
from multiprocessing import get_context
from multiprocessing.connection import wait
from threading import Thread
from typing import Any, NamedTuple
lazy from collections.abc import Callable, Generator, Sequence
lazy from multiprocessing.connection import Connection

from invoice_approval.reading.reader import NotFinishedError, NotReadError, WhyNotRead

MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 32 * 1024 * 1024
MAX_PAGES = 10
MAX_LETTERS = 20_000
MAX_SECONDS = 10
MAX_MEMORY_BYTES = 512 * 1024 * 1024
SECONDS_BETWEEN_MEMORY_CHECKS = 0.02
EXIT_CODE_WHEN_OUT_OF_MEMORY = 77

STREAM = re.compile(rb"stream\r?\n(.*?)endstream", re.DOTALL)
END_OF_ASCII85 = b"~>"

pdfium: Any = import_module("pypdfium2")
functions: Any = import_module("pypdfium2.raw")


class Letter(NamedTuple):
    text: str
    left: float
    bottom: float
    right: float
    top: float


type Pages = tuple[tuple[Letter, ...], ...]
type PdfDocument = Any
type PdfText = Any
type Task[T] = Callable[[PdfDocument], T]


def read_letters(pdf: bytes) -> Pages:
    return run_within_limits(letters_of, pdf)


def run_within_limits[T](
    task: Task[T],
    pdf: bytes,
    too_slow: WhyNotRead = WhyNotRead.TOO_SLOW_TO_OPEN,
) -> T:
    if len(pdf) > MAX_BYTES:
        raise NotReadError(WhyNotRead.FILE_TOO_LARGE)
    context = get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_send_result,
        args=(sender, task, pdf, MAX_MEMORY_BYTES),
        daemon=True,
    )
    with _ctrl_c_put_off():
        process.start()
    sender.close()
    try:
        if not wait([receiver, process.sentinel], MAX_SECONDS):
            raise NotFinishedError(too_slow)
        _expect_an_answer(wait([receiver], 0))
        result: T | WhyNotRead = receiver.recv()
    except EOFError:
        process.join()
        is_out_of_memory = process.exitcode == EXIT_CODE_WHEN_OUT_OF_MEMORY
        raise NotFinishedError(
            WhyNotRead.TOO_MUCH_MEMORY if is_out_of_memory else WhyNotRead.STOPPED,
        ) from None
    finally:
        process.kill()
        process.join()
        receiver.close()
    if isinstance(result, WhyNotRead):
        raise NotReadError(result)
    return result


def _expect_an_answer(ready: Sequence[object]) -> None:
    if not ready:
        raise EOFError


@contextmanager
def _ctrl_c_put_off() -> Generator[None]:
    if sys.platform == "win32":
        yield
        return
    before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


def _send_result(
    sender: Connection,
    task: Task[object],
    pdf: bytes,
    max_memory: int,
) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    Thread(target=_stop_when_over, args=(max_memory,), daemon=True).start()
    try:
        sender.send(_open_and_run(task, pdf))
    except NotReadError as error:
        sender.send(error.why)


def _stop_when_over(max_memory: int) -> None:
    if sys.platform == "win32":
        return
    limit = _most_memory_used() + max_memory
    while _most_memory_used() <= limit:
        time.sleep(SECONDS_BETWEEN_MEMORY_CHECKS)
    os._exit(EXIT_CODE_WHEN_OUT_OF_MEMORY)


def _most_memory_used() -> int:
    resource: Any = import_module("resource")
    unit = 1 if sys.platform == "darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit


def _open_and_run[T](task: Task[T], pdf: bytes) -> T:
    if _unpacks_to_too_much(pdf):
        raise NotReadError(WhyNotRead.TOO_MUCH_MEMORY)
    with errors_of_the_file():
        document = pdfium.PdfDocument(pdf)
    if len(document) > MAX_PAGES:
        raise NotReadError(WhyNotRead.TOO_MANY_PAGES)
    return task(document)


@contextmanager
def errors_of_the_file() -> Generator[None]:
    try:
        yield
    except pdfium.PdfiumError as error:
        needs_password = error.err_code == functions.FPDF_ERR_PASSWORD
        raise NotReadError(
            WhyNotRead.NEEDS_PASSWORD if needs_password else WhyNotRead.NOT_A_PDF,
        ) from error


def _unpacks_to_too_much(pdf: bytes) -> bool:
    room = MAX_UNPACKED_BYTES
    for stream in STREAM.finditer(pdf):
        packed = stream[1].strip()
        try:
            if packed.endswith(END_OF_ASCII85):
                packed = a85decode(packed.removesuffix(END_OF_ASCII85))
            room -= len(zlib.decompressobj().decompress(packed, room + 1))
        except ValueError, zlib.error:
            continue
        if room < 0:
            return True
    return False


def character_at(text: PdfText, index: int) -> str:
    if functions.FPDFText_IsHyphen(text, index) == 1:
        return "-"
    return chr(functions.FPDFText_GetUnicode(text, index))


@errors_of_the_file()
def letters_of(document: PdfDocument) -> Pages:
    texts = [page.get_textpage() for page in document]
    if sum(text.count_chars() for text in texts) > MAX_LETTERS:
        raise NotReadError(WhyNotRead.TOO_MUCH_TEXT)
    return tuple(
        tuple(
            Letter(
                character_at(text, index),
                *text.get_charbox(index, loose=True),
            )
            for index in range(text.count_chars())
            if not functions.FPDFText_IsGenerated(text, index)
        )
        for text in texts
    )

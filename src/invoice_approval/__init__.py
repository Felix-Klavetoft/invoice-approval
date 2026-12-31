import atexit
import os
import select
import sys
lazy from types import TracebackType

EXIT_CODE_WHEN_STOPPED = 130
NOTHING_READS = "Stopped. Nothing reads the output any more.\n"


def say_why_it_stopped(
    kind: type[BaseException],
    error: BaseException,
    trace: TracebackType | None,
) -> None:
    if issubclass(kind, KeyboardInterrupt):
        sys.stderr.write("Stopped.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)
    if issubclass(kind, BrokenPipeError) and is_output_closed():
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.stderr.write(NOTHING_READS)
        sys.exit(1)
    sys.__excepthook__(kind, error, trace)


def write_the_last_output() -> None:
    if is_the_rest_refused():
        sys.stderr.write(NOTHING_READS)
        os._exit(1)


def is_output_closed() -> bool:
    return sys.stdout is not None and (is_the_rest_refused() or has_no_reader())


def is_the_rest_refused() -> bool:
    try:
        if sys.stdout is not None:
            sys.stdout.flush()
    except OSError as error:
        return isinstance(error, BrokenPipeError)
    return False


def has_no_reader() -> bool:
    if sys.platform == "win32":
        return False
    output = select.poll()
    output.register(sys.stdout, select.POLLOUT)
    return any(state & (select.POLLERR | select.POLLHUP) for _, state in output.poll(0))


sys.excepthook = say_why_it_stopped
atexit.register(write_the_last_output)

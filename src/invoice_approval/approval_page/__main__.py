import asyncio
import sys
from argparse import ArgumentParser, ArgumentTypeError
from functools import partial
from pathlib import Path
lazy from collections.abc import Sequence

import uvicorn

from invoice_approval.approval_page.core import Core, NoAnswerError, client_of
from invoice_approval.approval_page.web import LOCAL, create_page
from invoice_approval.local_issuer import (
    USERS,
    KeyFileError,
    claims_of,
    read_private_key,
    sign,
)

ADDRESS = "127.0.0.1"
LAST_PORT = 65535


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.approval_page",
        description="Show the invoices that wait for a person in a browser on this"
        " computer. It works only with a core service in local mode, where test users"
        " sign in.",
    )
    parser.add_argument("--port", type=read_port, default=8010)
    parser.add_argument("--core-port", type=read_port, default=8000)
    parser.add_argument("--key", type=Path, default=Path("test-issuer/private.pem"))
    options = parser.parse_args(arguments)
    if not options.key.is_file():
        parser.error(f"{options.key} is not a file")
    try:
        read_private_key(options.key)
    except KeyFileError as error:
        parser.error(str(error))
    try:
        mode = asyncio.run(read_mode(options.core_port))
    except NoAnswerError:
        sys.exit(
            f"No core service answers at {ADDRESS}:{options.core_port}. Start it, or"
            " name its port with --core-port.",
        )
    if mode != LOCAL:
        sys.exit(
            f"The core service at {ADDRESS}:{options.core_port} is in {mode} mode. This"
            " page signs in test users, so it works only with local mode.",
        )
    app = create_page(
        Core(client_of(options.core_port)),
        partial(token_of, key=options.key),
        options.port,
    )
    sys.stdout.write(f"Open http://{ADDRESS}:{options.port} in a browser.\n")
    sys.stdout.flush()
    uvicorn.run(app, host=ADDRESS, port=options.port, access_log=False)


def read_port(text: str) -> int:
    if text.isascii() and text.isdigit() and 0 < int(text) <= LAST_PORT:
        return int(text)
    message = f"{text} is not a port from 1 to {LAST_PORT}"
    raise ArgumentTypeError(message)


async def read_mode(port: int) -> str:
    async with client_of(port) as client:
        return await Core(client).mode()


def token_of(user: str, key: Path) -> str:
    return sign(claims_of(USERS[user]), key)


if __name__ == "__main__":
    main()

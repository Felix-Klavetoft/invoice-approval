from contextlib import contextmanager
lazy from collections.abc import Generator

import psycopg

DATABASE = "invoice_approval"
ROLE = "core_service"
CONNECT_SECONDS = 5
NO_ANSWER = (
    "The database does not answer. Start it, name its settings as in"
    " uv run --env-file .env, and run the program again."
)


class WrongIsolationError(Exception):
    pass


@contextmanager
def transaction(caller: str) -> Generator[psycopg.Connection]:
    with psycopg.connect(
        dbname=DATABASE,
        user=ROLE,
        connect_timeout=CONNECT_SECONDS,
    ) as connection:
        connection.execute(
            "SELECT set_config('invoicing.caller', %s, true)",
            [caller],
        )
        yield connection


def require_read_committed(connection: psycopg.Connection) -> None:
    [(level,)] = connection.execute("SHOW transaction_isolation")
    if level != "read committed":
        message = (
            f"The transaction is {level}. It has to be read committed, so that it"
            " sees what another transaction saved while it waited for a lock."
        )
        raise WrongIsolationError(message)

from datetime import timedelta
from typing import NamedTuple
lazy from datetime import datetime
lazy from uuid import UUID

lazy import psycopg

LONGEST_TURN = timedelta(minutes=5)
PAUSES = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
)
MOST_TRIES = len(PAUSES) + 1
MOST_TRIES_TO_CHECK = 2 * MOST_TRIES


class Turn(NamedTuple):
    invoice_id: UUID
    tries: int


class Left(NamedTuple):
    invoices: int
    next_try: datetime | None


def take_turn(connection: psycopg.Connection) -> Turn | None:
    while oldest := connection.execute(
        """
        SELECT id FROM invoices WHERE state = 'received' AND NOT EXISTS (
            SELECT FROM reading_turns
            WHERE invoice_id = invoices.id AND not_before > now()
        )
        ORDER BY id LIMIT 1
        """,
    ).fetchone():
        taken = connection.execute(
            """
            INSERT INTO reading_turns AS turn (invoice_id, tries, not_before)
            VALUES (%s, 1, now() + %s)
            ON CONFLICT (invoice_id) DO UPDATE
            SET tries = turn.tries + 1, not_before = excluded.not_before
            WHERE turn.not_before <= now()
            RETURNING invoice_id, tries
            """,
            [*oldest, LONGEST_TURN],
        ).fetchone()
        if taken is not None:
            return Turn(*taken)
    return None


def put_off(connection: psycopg.Connection, turn: Turn, pause: timedelta) -> None:
    connection.execute(
        """
        UPDATE reading_turns SET not_before = now() + %s
        WHERE invoice_id = %s AND tries = %s
        """,
        [pause, *turn],
    )


def give_back(connection: psycopg.Connection, turn: Turn) -> None:
    connection.execute(
        """
        UPDATE reading_turns SET tries = tries - 1, not_before = now()
        WHERE invoice_id = %s AND tries = %s
        """,
        turn,
    )


def count_left(connection: psycopg.Connection) -> Left:
    [(count, next_try)] = connection.execute(
        """
        SELECT count(*), min(coalesce(not_before, now()))
        FROM invoices LEFT JOIN reading_turns ON invoice_id = id
        WHERE state = 'received'
        """,
    )
    return Left(count, next_try)

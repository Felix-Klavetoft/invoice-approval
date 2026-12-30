import json
import os
import sys
from argparse import ArgumentParser
from pathlib import Path
lazy from collections.abc import Sequence

import psycopg

from invoice_approval.database import NO_ANSWER, transaction

EXIT_CODE_WHEN_STOPPED = 130


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.export",
        description="Write each approved invoice that is not written yet to a file in"
        " a folder, named after its id. Nothing is paid.",
    )
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args(arguments).folder
    if not folder.is_dir():
        parser.error(f"{folder} is not a folder")
    try:
        while name := export_next(folder):
            sys.stdout.write(f"{name}: written\n")
    except psycopg.OperationalError as error:
        sys.exit(f"{NO_ANSWER} {error}")
    except OSError as error:
        sys.exit(f"The export stopped. Run it again. {error}")
    except KeyboardInterrupt:
        sys.stderr.write("Stopped. Run the same command again to go on.\n")
        sys.exit(EXIT_CODE_WHEN_STOPPED)


def export_next(folder: Path) -> str | None:
    with transaction("export") as connection:
        row = connection.execute(
            """
            SELECT id, invoice_id, content FROM exports WHERE written_at IS NULL
            ORDER BY id LIMIT 1 FOR UPDATE
            """,
        ).fetchone()
        if row is None:
            return None
        export_id, invoice_id, content = row
        name = f"{invoice_id}.json"
        write_whole(folder / name, json.dumps(content, indent=2, sort_keys=True))
        connection.execute(
            "UPDATE exports SET written_at = now() WHERE id = %s",
            [export_id],
        )
    return name


def write_whole(path: Path, text: str) -> None:
    unfinished = path.with_suffix(".unfinished")
    with unfinished.open("w", encoding="utf-8") as file:
        file.write(f"{text}\n")
        file.flush()
        os.fsync(file.fileno())
    unfinished.replace(path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


if __name__ == "__main__":
    main()

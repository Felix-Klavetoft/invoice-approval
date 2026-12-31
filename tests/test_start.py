import json
import os
import socket
import subprocess
import sys
from contextlib import suppress
from shutil import copy, copytree
lazy from pathlib import Path

import pytest

STUBS = {
    "docker": """case "$2" in
	up) exit "$DATABASE_FAILS" ;;
	exec) cat >> upgrade; exit "$UPGRADE_FAILS" ;;
esac""",
    "uv": """case "$*" in
	*sample_invoices*)
		mkdir -p samples/invoices
		touch samples/invoices/0041.pdf
		echo '[{"number": "S-1"}]' > samples/suppliers.json
		echo '[{"number": "PO-1", "lines": []}]' > samples/purchase_orders.json
		;;
	*uvicorn*)
		echo "Uvicorn running"
		[ "$LOAD_FAILS" != password ] || echo "password authentication failed"
		echo "The last line of the core service"
		[ "$CORE_STOPS" = no ] || exec sleep 2
		exec sleep 30
		;;
	*simulated_foundry* | *approval_page*)
		echo "Uvicorn running"
		exec sleep 30
		;;
esac""",
    "curl": """while [ "$1" != --data ]; do shift; done
[ "$LOAD_FAILS" != no ] || exec echo "$2"
echo '{"detail": "The database does not answer."}'
exit 22""",
}


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
def test_a_taken_port_ends_the_start_before_anything_is_started(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    copy("scripts/start.sh", tmp_path / "scripts")

    with socket.socket() as other_program:
        other_program.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with suppress(OSError):
            other_program.bind(("127.0.0.1", 8010))
            other_program.listen()
        answer = subprocess.run(
            ["/bin/bash", "scripts/start.sh"],
            cwd=tmp_path,
            capture_output=True,
            check=False,
            text=True,
        )

    assert answer.returncode == 1
    assert "8010" in answer.stderr
    assert "Ready" not in answer.stdout
    assert [path.name for path in tmp_path.iterdir()] == ["scripts"]


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
@pytest.mark.parametrize(
    ("faults", "messages", "is_told_to_delete"),
    [
        ({"DATABASE_FAILS": "1"}, ["write another port as PGPORT in .env"], False),
        (
            {"UPGRADE_FAILS": "3"},
            [
                "the database was not upgraded. The lines above say why.",
                "If they name a lock, stop the programs that use the database first.",
                "start.sh: the database could not be upgraded. See the lines above",
            ],
            False,
        ),
        (
            {"LOAD_FAILS": "yes"},
            [
                "one of the suppliers was not loaded.",
                "The database does not answer.",
                "could not be loaded. See the lines above",
            ],
            False,
        ),
        (
            {"LOAD_FAILS": "password"},
            ["the database has another password than .env, because it was made with"],
            True,
        ),
    ],
    ids=["no database", "no upgrade", "no answer", "another password"],
)
def test_a_start_that_fails_says_why_and_what_to_do(
    faults: dict[str, str],
    messages: list[str],
    tmp_path: Path,
    *,
    is_told_to_delete: bool,
) -> None:
    answer = start(tmp_path, **faults)

    assert answer.returncode == 1
    assert ("delete" in answer.stderr) is is_told_to_delete
    for message in messages:
        assert message in answer.stderr
    assert ("up to date" in answer.stdout) is ("LOAD_FAILS" in faults)


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
def test_a_program_that_stops_later_is_named_with_its_log_and_ends_the_start(
    tmp_path: Path,
) -> None:
    answer = start(tmp_path, CORE_STOPS="yes")

    assert answer.returncode == 1
    assert "Ready. The approval page is at" in answer.stdout
    assert "The last line of the core service\nstart.sh: The core service has" in (
        answer.stderr
    )
    assert "The approval page has stopped" not in answer.stderr
    upgrade = (tmp_path / "database" / "5-upgrade.sql").read_text()
    assert (tmp_path / "upgrade").read_text() == upgrade
    assert "The database is up to date.\n" in answer.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="start.sh needs macOS or Linux")
def test_a_folder_without_the_hundred_samples_is_named(tmp_path: Path) -> None:
    (tmp_path / "samples").mkdir()

    answer = start(tmp_path)

    assert answer.returncode == 1
    assert "the folder samples does not hold the 100 sample invoices" in answer.stderr


CORE_THAT_KEEPS_WHAT_IS_CHANGED = """#!/bin/bash
while [ "$1" != --data ]; do shift; done
echo "$3" >> asked
jq '(input[.order_number // .supplier_number]) // .' <(echo "$2") changed
"""


@pytest.mark.skipif(sys.platform == "win32", reason="load-samples.sh needs a shell")
def test_loading_the_samples_keeps_what_is_saved_and_says_what_differs(
    tmp_path: Path,
) -> None:
    copy_with_stubs(tmp_path)
    (tmp_path / "bin" / "curl").write_text(CORE_THAT_KEEPS_WHAT_IS_CHANGED)
    write_samples(tmp_path, SUPPLIERS, ORDERS)
    changed: dict[str, dict[str, object]] = {
        "S-1": {"supplier_number": "S-1", "name": "Mine", "bank_account": "ZZ00"},
        "PO-2": {"order_number": "PO-2", "lines": []},
    }
    (tmp_path / "changed").write_text(json.dumps(changed))

    answer = load_samples(tmp_path)

    asked = (tmp_path / "asked").read_text().split()
    core = "http://127.0.0.1:8000"
    assert (
        asked
        == [f"{core}/suppliers?keep_saved=true"] * 3
        + [
            f"{core}/purchase-orders?keep_saved=true",
        ]
        * 2
    )
    assert "Loaded 2 suppliers and 1 purchase orders." in answer.stdout
    assert "Left 1 suppliers and 1 purchase orders as they are saved" in answer.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="load-samples.sh needs a shell")
@pytest.mark.parametrize(
    "orders",
    [json.dumps([{"number": "PO-1", "supplier_number": "S-1"}]), '[{"number": ', ""],
    ids=["without lines", "cut off", "empty"],
)
def test_a_file_that_cannot_be_used_ends_the_load_before_anything_is_sent(
    orders: str,
    tmp_path: Path,
) -> None:
    copy_with_stubs(tmp_path)
    (tmp_path / "bin" / "curl").write_text(CORE_THAT_KEEPS_WHAT_IS_CHANGED)
    write_samples(tmp_path, SUPPLIERS, [])
    (tmp_path / "samples" / "purchase_orders.json").write_text(orders)

    answer = load_samples(tmp_path)

    assert answer.returncode == 1
    assert "samples/purchase_orders.json could not be read, or it is empty" in (
        answer.stderr
    )
    assert answer.stdout == ""
    assert not (tmp_path / "asked").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="load-samples.sh needs a shell")
def test_an_empty_answer_is_not_taken_for_a_saved_record(tmp_path: Path) -> None:
    copy_with_stubs(tmp_path)
    (tmp_path / "bin" / "curl").write_text("#!/bin/bash\n")
    write_samples(tmp_path, SUPPLIERS, ORDERS)

    answer = load_samples(tmp_path)

    assert answer.returncode == 1
    assert answer.stdout == ""
    message = "did not say what is saved for one of the suppliers"
    assert message in answer.stderr


SUPPLIERS = [
    {"number": number, "name": "Birch Paper Ltd", "bank_account": "ZZ00"}
    for number in ("S-1", "S-2", "S-3")
]
ORDERS = [
    {
        "number": number,
        "supplier_number": "S-1",
        "currency": "GBP",
        "lines": [{"description": "Paper", "quantity": 2, "unit_price": "4.50"}],
    }
    for number in ("PO-1", "PO-2")
]


def write_samples(folder: Path, suppliers: object, orders: object) -> None:
    (folder / "samples").mkdir()
    (folder / "samples" / "suppliers.json").write_text(json.dumps(suppliers))
    (folder / "samples" / "purchase_orders.json").write_text(json.dumps(orders))


def load_samples(folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", "scripts/load-samples.sh", "samples"],
        cwd=folder,
        env=with_stubs(folder),
        capture_output=True,
        check=False,
        text=True,
    )


def start(folder: Path, **chosen: str) -> subprocess.CompletedProcess[str]:
    copy_with_stubs(folder)
    script = folder / "scripts" / "start.sh"
    script.write_text(script.read_text().replace("in 8000 8010 8020", "in 1 2 3"))
    return subprocess.run(
        ["/bin/bash", "scripts/start.sh"],
        cwd=folder,
        env=with_stubs(folder, **chosen),
        capture_output=True,
        check=False,
        text=True,
    )


def copy_with_stubs(folder: Path) -> None:
    copytree("scripts", folder / "scripts")
    copytree("database", folder / "database")
    (folder / "bin").mkdir()
    for name, script in STUBS.items():
        (folder / "bin" / name).write_text(f"#!/bin/bash\n{script}\n")
        (folder / "bin" / name).chmod(0o755)


def with_stubs(folder: Path, **chosen: str) -> dict[str, str]:
    path = f"{folder / 'bin'}:{os.environ['PATH']}"
    choices = {
        "DATABASE_FAILS": "0",
        "UPGRADE_FAILS": "0",
        "LOAD_FAILS": "no",
        "CORE_STOPS": "no",
    }
    return {**os.environ, "PATH": path, **choices, **chosen}

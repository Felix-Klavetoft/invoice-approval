import json
from decimal import Decimal
lazy from collections.abc import Callable
lazy from pathlib import Path
lazy from uuid import UUID

import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient

from integration.test_approval import approve, change_account, correct, waiting
from integration.test_matching import load, match_alone, read, values
from invoice_approval import export


class StoppedError(Exception):
    pass


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    earlier, folder = tmp_path / "earlier", tmp_path / "exports"
    earlier.mkdir()
    folder.mkdir()
    export.main([str(earlier)])
    return folder


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def is_written(admin: psycopg.Connection, invoice_id: UUID) -> bool:
    [(written,)] = admin.execute(
        "SELECT written_at IS NOT NULL FROM exports WHERE invoice_id = %s",
        [invoice_id],
    )
    return written


def test_every_approved_invoice_is_written_once_as_it_was_approved(
    vera: TestClient,
    folder: Path,
) -> None:
    load("Export")
    through = read(values("Export", "E-1", quantity=4))
    match_alone(through)
    by_a_person = waiting("Export", "E-2")
    export.main([str(folder)])
    before_the_approval = names(folder)
    approve(vera, by_a_person)
    change_account("Export", "GB00 TEST 0003")

    export.main([str(folder)])
    files = names(folder)
    written = json.loads((folder / f"{by_a_person}.json").read_text())
    for name in files:
        (folder / name).unlink()
    export.main([str(folder)])

    assert before_the_approval == [f"{through}.json"]
    assert files == sorted([f"{through}.json", f"{by_a_person}.json"])
    assert names(folder) == []
    assert written == {
        "invoice_id": str(by_a_person),
        "supplier_number": "S-Export",
        "supplier": "Export Ltd",
        "bank_account": "GB00 TEST 0001",
        "invoice_number": "E-2",
        "order_number": "PO-Export",
        "date": "2026-03-14",
        "currency": "GBP",
        "lines": [
            {
                "description": "Copy paper A4",
                "quantity": "6",
                "unit_price": "4.50",
                "amount": "27.00",
            },
        ],
        "tax": "0",
        "total": "27.00",
    }


@pytest.mark.parametrize(
    ("sent", "plain"),
    [
        ({"tax": "1E-7", "total": "270000001E-7"}, ["0.0000001", "27.0000001"]),
        ({"tax": "0E-99", "total": "2.7E+1"}, ["0", "27"]),
    ],
)
def test_amounts_are_saved_and_exported_in_plain_digits(
    vera: TestClient,
    folder: Path,
    sent: dict[str, str],
    plain: list[str],
) -> None:
    name = f"Digits {sent['tax']}"
    load(name)
    invoice_id = waiting(name, "1", document_faults=(), total=Decimal(28))

    corrected = correct(vera, invoice_id, **sent)
    export.main([str(folder)])

    saved = vera.get(f"/invoices/{invoice_id}").json()["values"]
    written = json.loads((folder / f"{invoice_id}.json").read_text())
    assert corrected.json()["state"] == "approved"
    assert [saved["tax"], saved["total"]] == plain
    assert [written["tax"], written["total"]] == plain


def stop(*_arguments: object) -> None:
    raise StoppedError


def write_and_stop(write: Callable[[Path, str], None]) -> Callable[[Path, str], None]:
    def write_then_stop(path: Path, text: str) -> None:
        write(path, text)
        raise StoppedError

    return write_then_stop


@pytest.mark.parametrize("place", ["before the write", "halfway", "after the write"])
def test_a_stop_at_any_point_gives_one_whole_file_after_the_next_run(
    folder: Path,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    place: str,
) -> None:
    name = f"Stop {place}"
    load(name)
    invoice_id = read(values(name, "1"))
    match_alone(invoice_id)
    left = {
        "before the write": [],
        "halfway": [f"{invoice_id}.unfinished"],
        "after the write": [f"{invoice_id}.json"],
    }

    with monkeypatch.context() as patch:
        match place:
            case "before the write":
                patch.setattr(export, "write_whole", stop)
            case "halfway":
                patch.setattr("os.fsync", stop)
            case _:
                patch.setattr(export, "write_whole", write_and_stop(export.write_whole))
        with pytest.raises(StoppedError):
            export.main([str(folder)])
    after_the_stop = names(folder)
    written_after_the_stop = is_written(admin, invoice_id)
    admin.commit()
    export.main([str(folder)])

    assert after_the_stop == left[place]
    assert not written_after_the_stop
    assert names(folder) == [f"{invoice_id}.json"]
    content = json.loads((folder / f"{invoice_id}.json").read_text())
    assert content["invoice_id"] == str(invoice_id)
    assert is_written(admin, invoice_id)

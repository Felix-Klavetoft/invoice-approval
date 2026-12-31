from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from importlib import import_module
from itertools import combinations, cycle, islice
from multiprocessing import get_context
from pathlib import Path
from typing import Any
lazy from collections.abc import Callable, Sequence

import pytest
from pydantic import TypeAdapter

from invoice_approval.sample_invoices import special_cases
from invoice_approval.sample_invoices.__main__ import main
from invoice_approval.sample_invoices.answers import (
    InvoiceAnswers,
    SampleAnswers,
    Shown,
)
from invoice_approval.sample_invoices.model import PurchaseOrder, Supplier
from tests.os_errors import as_an_os_error_shows

COUNT = 45
DATE_FORMATS = {
    "classic": "%d %B %Y",
    "modern": "%Y-%m-%d",
    "typewriter": "%d-%b-%Y",
    "margin": "%a %d %b %Y",
    "form": "%B %d, %Y",
}
DEVELOPMENT = ("classic", "modern", "typewriter")
HELD_BACK = ("margin", "form")
CURRENCIES = {"EUR": "EUR", "€": "EUR"}
TEXT_OBJECT = 1
TOLERANCE_IN_POINTS = 0.1

type AnyShown = Shown[str] | Shown[int] | Shown[date] | Shown[Decimal]

pdfium: Any = import_module("pypdfium2")


@dataclass(frozen=True)
class WrittenSet:
    folder: Path
    layouts: tuple[str, ...]


@pytest.fixture(
    scope="module",
    name="written",
    params=[DEVELOPMENT, HELD_BACK],
    ids=["development", "held-back"],
)
def written_set(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> WrittenSet:
    layouts = request.param
    options = ["--held-back"] if layouts == HELD_BACK else []
    folder = tmp_path_factory.mktemp("samples")
    main([str(folder), "--count", str(COUNT), "--seed", "1", *options])
    return WrittenSet(folder, layouts)


@pytest.fixture(name="folder")
def written_folder(written: WrittenSet) -> Path:
    return written.folder


def read_answers(folder: Path) -> list[SampleAnswers]:
    adapter = TypeAdapter(SampleAnswers)
    paths = sorted((folder / "answers").iterdir())
    return [adapter.validate_json(path.read_bytes()) for path in paths]


def read_suppliers(folder: Path) -> tuple[Supplier, ...]:
    adapter = TypeAdapter(tuple[Supplier, ...])
    return adapter.validate_json((folder / "suppliers.json").read_bytes())


def read_orders(folder: Path) -> tuple[PurchaseOrder, ...]:
    adapter = TypeAdapter(tuple[PurchaseOrder, ...])
    return adapter.validate_json((folder / "purchase_orders.json").read_bytes())


def all_shown(invoice: InvoiceAnswers) -> list[AnyShown]:
    shown: list[AnyShown] = [
        invoice.supplier,
        invoice.invoice_number,
        invoice.order_number,
        invoice.date,
        invoice.currency,
        invoice.subtotal,
        invoice.tax,
        invoice.total,
        invoice.bank_account,
    ]
    for line in invoice.lines:
        shown.extend((line.item, line.description, line.quantity))
        shown.extend((line.unit_price, line.amount))
    return shown


def printed_amount(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def written_in_a_new_process(folder: Path, seed: int) -> dict[str, bytes]:
    arguments = [str(folder), "--count", "12", "--seed", str(seed)]
    process = get_context("spawn").Process(target=main, args=(arguments,))
    process.start()
    process.join()
    assert process.exitcode == 0
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_same_seed_writes_the_same_files(tmp_path: Path) -> None:
    first = written_in_a_new_process(tmp_path / "first", seed=7)
    second = written_in_a_new_process(tmp_path / "second", seed=7)
    other = written_in_a_new_process(tmp_path / "other", seed=8)

    assert len(first) == 26
    assert first == second
    assert first.keys() == other.keys()
    assert all(first[name] != other[name] for name in first)


def test_each_answer_is_the_text_at_its_place_in_the_pdf(written: WrittenSet) -> None:
    folder = written.folder
    pages_with_answers: set[tuple[str, int]] = set()
    for sample in read_answers(folder):
        document = pdfium.PdfDocument(folder / "invoices" / sample.file)
        texts = [page.get_textpage() for page in document]
        for shown in all_shown(sample.invoice):
            place = shown.place
            found = texts[place.page - 1].get_text_bounded(
                place.left,
                place.bottom,
                place.right,
                place.top,
            )
            assert found.strip() == shown.text, sample.file
            pages_with_answers.add((sample.layout, place.page))

    assert pages_with_answers == {
        (layout, page) for layout in written.layouts for page in (1, 2)
    }


def test_the_box_of_each_answer_holds_one_whole_text(folder: Path) -> None:
    for sample in read_answers(folder):
        document = pdfium.PdfDocument(folder / "invoices" / sample.file)
        drawn = [
            [text.get_bounds() for text in page.get_objects(filter=[TEXT_OBJECT])]
            for page in document
        ]
        for shown in all_shown(sample.invoice):
            place = shown.place
            (whole,) = (
                (left, bottom, right, top)
                for left, bottom, right, top in drawn[place.page - 1]
                if left < place.right
                and place.left < right
                and bottom < place.top
                and place.bottom < top
            )
            assert whole[0] >= place.left - TOLERANCE_IN_POINTS, shown
            assert whole[1] >= place.bottom - TOLERANCE_IN_POINTS, shown
            assert whole[2] <= place.right + TOLERANCE_IN_POINTS, shown
            assert whole[3] <= place.top + TOLERANCE_IN_POINTS, shown


def test_each_answer_has_the_value_that_its_text_says(folder: Path) -> None:
    for sample in read_answers(folder):
        invoice = sample.invoice
        printed_date = date.strptime(invoice.date.text, DATE_FORMATS[sample.layout])
        assert invoice.date.value == printed_date
        assert invoice.currency.value == CURRENCIES[invoice.currency.text]
        assert invoice.bank_account.value == invoice.bank_account.text.replace(" ", "")
        for name in (invoice.supplier, invoice.invoice_number, invoice.order_number):
            assert name.value == name.text
        for amount in (invoice.subtotal, invoice.tax, invoice.total):
            assert amount.value == printed_amount(amount.text)
        for line in invoice.lines:
            assert line.item.value == line.item.text
            assert line.description.value == line.description.text
            assert line.quantity.value == int(line.quantity.text)
            assert line.unit_price.value == printed_amount(line.unit_price.text)
            assert line.amount.value == printed_amount(line.amount.text)


def test_no_text_touches_other_text_or_leaves_the_page(folder: Path) -> None:
    for path in sorted((folder / "invoices").iterdir()):
        for page in pdfium.PdfDocument(path):
            width, height = page.get_size()
            boxes = [
                text.get_bounds() for text in page.get_objects(filter=[TEXT_OBJECT])
            ]
            for left, bottom, right, top in boxes:
                assert left > 0
                assert bottom > 0
                assert right < width
                assert top < height
            for one, other in combinations(boxes, 2):
                apart_sideways = one[2] <= other[0] or other[2] <= one[0]
                apart_in_height = one[3] <= other[1] or other[3] <= one[1]
                assert apart_sideways or apart_in_height, (path.name, one, other)


def test_invoices_add_up_and_match_their_supplier_and_order(folder: Path) -> None:
    suppliers = {supplier.number: supplier for supplier in read_suppliers(folder)}
    orders = {order.number: order for order in read_orders(folder)}
    samples = read_answers(folder)
    assert len(orders) == len(samples) == COUNT

    for sample in samples:
        invoice = sample.invoice
        order = orders[invoice.order_number.value]
        supplier = suppliers[order.supplier_number]
        assert invoice.supplier.value == supplier.name
        assert invoice.bank_account.value == supplier.bank_account
        assert invoice.currency.value == order.currency
        assert invoice.date.value > order.date

        ordered = {line.item: line for line in order.lines}
        assert [line.item.value for line in invoice.lines] == list(ordered)
        for line in invoice.lines:
            order_line = ordered[line.item.value]
            assert line.description.value == order_line.description
            assert line.unit_price.value == order_line.unit_price
            assert 1 <= line.quantity.value <= order_line.quantity
            assert line.amount.value == line.quantity.value * line.unit_price.value

        subtotal = sum(line.amount.value for line in invoice.lines)
        assert invoice.subtotal.value == subtotal
        assert invoice.total.value == subtotal + invoice.tax.value
        assert invoice.tax.value in {
            (subtotal * rate).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for rate in (Decimal("0.05"), Decimal("0.10"), Decimal("0.20"))
        }


def test_only_the_layouts_of_the_set_take_turns(written: WrittenSet) -> None:
    samples = read_answers(written.folder)

    turns = islice(cycle(written.layouts), COUNT)
    assert [sample.layout for sample in samples] == list(turns)


def test_invoice_numbers_are_unique(folder: Path) -> None:
    samples = read_answers(folder)

    assert len({sample.invoice.invoice_number.value for sample in samples}) == COUNT


def test_no_supplier_can_have_a_real_address_or_account(folder: Path) -> None:
    for supplier in read_suppliers(folder):
        assert supplier.bank_account.startswith("ZZ00")
        assert supplier.town.startswith("ZZ-")
        assert supplier.email.endswith(".example")


def test_a_folder_with_files_is_left_as_it_is(tmp_path: Path) -> None:
    kept = tmp_path / "kept.txt"
    kept.write_text("mine", encoding="utf-8")

    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path), "--count", "1", "--seed", "1"])

    assert stopped.value.code == 2
    assert list(tmp_path.iterdir()) == [kept]


@pytest.mark.parametrize("count", ["0", "-1", "ten"])
def test_a_count_below_one_writes_nothing(tmp_path: Path, count: str) -> None:
    folder = tmp_path / "samples"

    with pytest.raises(SystemExit) as stopped:
        main([str(folder), f"--count={count}", "--seed", "1"])

    assert stopped.value.code == 2
    assert not folder.exists()


def test_a_shortened_option_does_not_give_held_back_invoices(tmp_path: Path) -> None:
    folder = tmp_path / "samples"

    with pytest.raises(SystemExit) as stopped:
        main([str(folder), "--count", "1", "--seed", "1", "--held"])

    assert stopped.value.code == 2
    assert not folder.exists()


@pytest.mark.parametrize("there", [[], ["samples"]], ids=["new", "empty"])
@pytest.mark.parametrize(
    ("fault", "message"),
    [
        (KeyboardInterrupt(), ""),
        (
            OSError(28, "No space left on device"),
            "The sample invoices are not written. [Errno 28] No space left on device",
        ),
    ],
    ids=["ctrl-c", "full disk"],
)
def test_a_run_that_stops_halfway_leaves_nothing_and_can_be_run_again(
    fault: BaseException,
    message: str,
    there: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "samples"
    for name in there:
        (tmp_path / name).mkdir()
    command = [str(folder), "--count", "3", "--seed", "1"]
    write = Path.write_bytes

    def stop_at_the_second(path: Path, content: bytes) -> int:
        if path.name == "0002.pdf":
            raise fault
        return write(path, content)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "write_bytes", stop_at_the_second)
        with pytest.raises((KeyboardInterrupt, SystemExit)) as stopped:
            main(command)

    assert str(stopped.value) == message
    assert [path.name for path in tmp_path.rglob("*")] == there
    main(command)
    assert len(read_answers(folder)) == 3
    assert {path.name for path in folder.iterdir()} == {
        "suppliers.json",
        "purchase_orders.json",
        "invoices",
        "answers",
    }


@pytest.mark.parametrize("moves", range(5))
def test_a_stop_after_any_move_leaves_a_folder_that_is_whole_or_can_be_used(
    moves: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "samples"
    folder.mkdir(mode=0o700)
    mode = folder.stat().st_mode
    command = [str(folder), "--count", "1", "--seed", "1"]
    move = Path.rename
    moved: list[Path] = []

    def stop_after_the_moves(path: Path, target: Path) -> Path:
        if len(moved) == moves:
            raise KeyboardInterrupt
        moved.append(target)
        return move(path, target)

    with monkeypatch.context() as patched, suppress(KeyboardInterrupt):
        patched.setattr(Path, "rename", stop_after_the_moves)
        main(command)
    if not (folder / "suppliers.json").exists():
        main(command)

    assert [path.name for path in tmp_path.iterdir()] == ["samples"]
    assert len(list(folder.iterdir())) == 4
    assert folder.stat().st_mode == mode


def test_the_folder_that_you_are_in_is_not_replaced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as stopped:
        main([".", "--count", "1", "--seed", "1"])

    assert stopped.value.code == 2
    message = ". is the folder that you are in. Give a new folder inside it"
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("program", "options"),
    [(main, ["--count", "1", "--seed", "1"]), (special_cases.main, [])],
    ids=["sample invoices", "special cases"],
)
def test_a_folder_that_cannot_be_used_is_named(
    program: Callable[[Sequence[str]], None],
    options: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(path: Path) -> None:
        raise PermissionError(13, "Permission denied", path.name)

    (tmp_path / "file").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit) as not_written:
        program([str(tmp_path / "file" / "samples"), *options])
    monkeypatch.setattr(Path, "iterdir", refuse)
    with pytest.raises(SystemExit) as not_opened:
        program([str(tmp_path), *options])

    reason = str(not_written.value)
    assert reason.startswith("The sample invoices are not written. [")
    assert as_an_os_error_shows(tmp_path / "file") in reason
    assert not_opened.value.code == 2
    assert f"Permission denied: '{tmp_path.name}'" in capsys.readouterr().err

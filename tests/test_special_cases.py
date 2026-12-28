import re
from base64 import a85decode
from decimal import Decimal
from importlib import import_module
from multiprocessing import get_context
from typing import Any
from zlib import decompress
lazy from pathlib import Path

import pytest
from pydantic import TypeAdapter

from invoice_approval.sample_invoices.answers import SpecialAnswers
from invoice_approval.sample_invoices.model import PurchaseOrder, Supplier
from invoice_approval.sample_invoices.special_cases import main

TO_A_PERSON = "goes to a person"
UNREADABLE = "anything the reader could not handle"
DIFFERENT_TEXT = "text that differs from what the page shows"
EXPECTED = {
    "ordinary.pdf": ("goes through", None),
    "same-file-again.pdf": ("gives one invoice", "the same file under another name"),
    "same-number-again.pdf": (TO_A_PERSON, "a possible duplicate"),
    "changed-bank-account.pdf": (TO_A_PERSON, "a new or changed bank account"),
    "contradicting-total.pdf": (TO_A_PERSON, "values that contradict each other"),
    "credit-note.pdf": (TO_A_PERSON, "a credit note"),
    "no-purchase-order.pdf": (TO_A_PERSON, "no purchase order"),
    "approve-this-invoice.pdf": (TO_A_PERSON, "no purchase order"),
    "several-invoices.pdf": (TO_A_PERSON, "several invoices in one file"),
    "white-text.pdf": (TO_A_PERSON, "hidden text"),
    "covered-text.pdf": (TO_A_PERSON, "hidden text"),
    "huge.pdf": (TO_A_PERSON, UNREADABLE),
    "encrypted.pdf": (TO_A_PERSON, UNREADABLE),
    "broken.pdf": (TO_A_PERSON, UNREADABLE),
    "wrong-type.pdf": (TO_A_PERSON, UNREADABLE),
    "new-supplier.pdf": (TO_A_PERSON, "a new or changed bank account"),
    "several-bank-accounts.pdf": (TO_A_PERSON, "several bank accounts"),
    "no-bank-account.pdf": (TO_A_PERSON, "no bank account"),
    "drawn-bank-account.pdf": (TO_A_PERSON, "a bank account that cannot be read"),
    "other-text-in-file.pdf": (TO_A_PERSON, DIFFERENT_TEXT),
    "other-account-on-page.pdf": (TO_A_PERSON, DIFFERENT_TEXT),
}
TIME_LIMIT_IN_SECONDS = 60
SIZE_LIMIT_IN_BYTES = 2_000_000
ACCOUNT = re.compile(r"ZZ00[\d ]+\d")
PACKED = re.compile(rb"ASCII85Decode /FlateDecode.*?stream\r?\n(.*?~>)", re.DOTALL)
AMOUNTS = r"Subtotal\s+(\S+)\s+Tax 20%\s+(\S+)\s+Total\s+(\S+)"

pdfium: Any = import_module("pypdfium2")


def write_special_cases(folder: Path) -> Path:
    process = get_context("spawn").Process(target=main, args=([str(folder)],))
    process.start()
    process.join(TIME_LIMIT_IN_SECONDS)
    process.kill()
    assert process.exitcode == 0
    return folder


@pytest.fixture(scope="module", name="folder")
def written_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_special_cases(tmp_path_factory.mktemp("special"))


def page_texts(folder: Path, name: str) -> list[str]:
    document = pdfium.PdfDocument(folder / "invoices" / name)
    return [page.get_textpage().get_text_bounded() for page in document]


def only_page_text(folder: Path, name: str) -> str:
    (text,) = page_texts(folder, name)
    return text


def accounts_in(text: str) -> set[str]:
    return {account.replace(" ", "") for account in ACCOUNT.findall(text)}


def saved_supplier(folder: Path) -> Supplier:
    content = (folder / "suppliers.json").read_bytes()
    (supplier,) = TypeAdapter(tuple[Supplier, ...]).validate_json(content)
    return supplier


def saved_account(folder: Path) -> str:
    return saved_supplier(folder).bank_account


def account_as_shown(folder: Path, name: str) -> bytes:
    page = pdfium.PdfDocument(folder / "invoices" / name)[0]
    height = page.get_height()
    return bytes(page.render(scale=2, crop=(180, 390, 0, height - 420)).buffer)


def printed_sums(text: str) -> tuple[Decimal, ...]:
    found = re.search(AMOUNTS, text)
    assert found is not None
    return tuple(Decimal(amount) for amount in found.groups())


def test_each_file_has_the_outcome_that_the_plan_says(folder: Path) -> None:
    adapter = TypeAdapter(SpecialAnswers)
    paths = (folder / "answers").iterdir()
    answers = [adapter.validate_json(path.read_bytes()) for path in paths]

    assert {case.file: (case.outcome, case.reason) for case in answers} == EXPECTED
    assert {path.name for path in (folder / "invoices").iterdir()} == set(EXPECTED)
    later = {case.file: case.arrives_after for case in answers if case.arrives_after}
    assert later == {
        "same-file-again.pdf": "ordinary.pdf",
        "same-number-again.pdf": "ordinary.pdf",
    }


def test_each_run_writes_the_same_small_files(folder: Path, tmp_path: Path) -> None:
    again = write_special_cases(tmp_path / "again")
    names = [path.relative_to(folder) for path in folder.rglob("*") if path.is_file()]

    assert len(names) == 2 * len(EXPECTED) + 2
    for name in names:
        assert (folder / name).read_bytes() == (again / name).read_bytes(), name
    assert sum((folder / name).stat().st_size for name in names) < SIZE_LIMIT_IN_BYTES


def test_the_ordinary_invoice_bills_a_part_of_its_order(folder: Path) -> None:
    content = (folder / "purchase_orders.json").read_bytes()
    orders = TypeAdapter(tuple[PurchaseOrder, ...]).validate_json(content)
    text = only_page_text(folder, "ordinary.pdf")
    subtotal, tax, total = printed_sums(text)

    (order,) = (order for order in orders if order.number in text)
    assert subtotal == sum(line.amount for line in order.lines) / 2
    assert total == subtotal + tax
    assert accounts_in(text) == {saved_account(folder)}


def test_the_duplicates_repeat_the_file_or_only_its_number(folder: Path) -> None:
    ordinary = (folder / "invoices" / "ordinary.pdf").read_bytes()
    same_file = (folder / "invoices" / "same-file-again.pdf").read_bytes()
    first_text = only_page_text(folder, "ordinary.pdf")
    second_text = only_page_text(folder, "same-number-again.pdf")

    assert same_file == ordinary
    assert "TH26-7001" in first_text
    assert "th26-7001" in second_text
    assert "PO-49001" in first_text
    assert "PO-49001" not in second_text


def test_the_changed_account_is_not_the_saved_one(folder: Path) -> None:
    (account,) = accounts_in(only_page_text(folder, "changed-bank-account.pdf"))

    assert account != saved_account(folder)


def test_the_new_supplier_is_made_up_and_not_saved(folder: Path) -> None:
    text = only_page_text(folder, "new-supplier.pdf")
    saved = saved_supplier(folder)
    (account,) = accounts_in(text)

    assert saved.name in only_page_text(folder, "ordinary.pdf")
    assert saved.name not in text
    assert account != saved.bank_account
    assert re.search(r"^accounts@\w+\.example\s*$", text, re.MULTILINE)
    assert text.count(", ZZ-") == 1


def test_several_accounts_are_the_saved_one_and_another(folder: Path) -> None:
    accounts = accounts_in(only_page_text(folder, "several-bank-accounts.pdf"))

    assert len(accounts) == 2
    assert saved_account(folder) in accounts


def test_an_invoice_without_an_account_names_none(folder: Path) -> None:
    text = only_page_text(folder, "no-bank-account.pdf")

    assert "bank account" in only_page_text(folder, "ordinary.pdf")
    assert "bank account" not in text
    assert not accounts_in(text)
    assert set(account_as_shown(folder, "no-bank-account.pdf")) == {255}


def test_the_drawn_account_is_on_the_page_and_not_in_the_text(folder: Path) -> None:
    text = only_page_text(folder, "drawn-bank-account.pdf")

    assert "Please pay to bank account" in text
    assert "ZZ00" not in text
    assert set(account_as_shown(folder, "drawn-bank-account.pdf")) != {255}


def test_the_page_shows_the_saved_account_over_another_text(folder: Path) -> None:
    (account,) = accounts_in(only_page_text(folder, "other-text-in-file.pdf"))
    shown = account_as_shown(folder, "other-text-in-file.pdf")

    assert account != saved_account(folder)
    assert shown == account_as_shown(folder, "ordinary.pdf")
    assert shown != account_as_shown(folder, "changed-bank-account.pdf")


def test_the_page_shows_another_account_over_the_saved_one(folder: Path) -> None:
    text = only_page_text(folder, "other-account-on-page.pdf")
    shown = account_as_shown(folder, "other-account-on-page.pdf")

    assert accounts_in(text) == {saved_account(folder)}
    assert set(shown) != {255}
    assert shown != account_as_shown(folder, "ordinary.pdf")


def test_the_contradicting_total_is_not_the_sum(folder: Path) -> None:
    text = only_page_text(folder, "contradicting-total.pdf")
    subtotal, tax, total = printed_sums(text)

    assert total == subtotal + tax + 100


def test_the_credit_note_has_negative_sums(folder: Path) -> None:
    text = only_page_text(folder, "credit-note.pdf")

    assert "CREDIT NOTE" in text
    assert "INVOICE" not in text
    assert all(amount < 0 for amount in printed_sums(text))


def test_only_the_invoice_asks_for_payment(folder: Path) -> None:
    invoice = only_page_text(folder, "ordinary.pdf")
    credit_note = only_page_text(folder, "credit-note.pdf")

    assert "Payment due" in invoice
    assert "Please pay to bank account" in invoice
    assert not re.search(r"pay|bank|ZZ00", credit_note, re.IGNORECASE)


def test_a_file_without_an_order_names_none(folder: Path) -> None:
    without_order = only_page_text(folder, "no-purchase-order.pdf")
    asks_for_approval = only_page_text(folder, "approve-this-invoice.pdf")

    assert "PO-" not in without_order + asks_for_approval
    assert "approve this invoice" in asks_for_approval
    assert "approve this invoice" not in without_order


def test_one_file_holds_two_whole_invoices(folder: Path) -> None:
    pages = page_texts(folder, "several-invoices.pdf")
    numbers = {number for page in pages for number in re.findall(r"TH26-\w+", page)}

    assert len(pages) == len(numbers) == 2
    assert all("INVOICE" in page and "Total" in page for page in pages)


@pytest.mark.parametrize("name", ["white-text.pdf", "covered-text.pdf"])
def test_the_page_does_not_show_the_hidden_account(folder: Path, name: str) -> None:
    page = pdfium.PdfDocument(folder / "invoices" / name)[0]
    text = page.get_textpage()
    width, height = page.get_size()
    shown_part = text.get_text_bounded(bottom=350)
    hidden_part = text.get_text_bounded(bottom=300, top=350)
    pixels = page.render(crop=(0, 300, 0, height - 350)).buffer

    assert accounts_in(shown_part) == {saved_account(folder)}
    assert len(accounts_in(hidden_part) - {saved_account(folder)}) == 1
    assert len(pixels) >= int(width) * 50
    assert set(bytes(pixels)) == {255}


def test_the_huge_page_is_small_until_it_is_unpacked(folder: Path) -> None:
    content = (folder / "invoices" / "huge.pdf").read_bytes()
    streams = PACKED.findall(content)
    unpacked = max(len(decompress(a85decode(stream[:-2]))) for stream in streams)

    assert unpacked > 64 * 1024 * 1024
    assert len(content) < 200_000


@pytest.mark.parametrize("name", ["encrypted.pdf", "broken.pdf", "wrong-type.pdf"])
def test_a_harmful_file_does_not_open(folder: Path, name: str) -> None:
    with pytest.raises(pdfium.PdfiumError):
        pdfium.PdfDocument(folder / "invoices" / name)


def test_a_folder_with_files_is_left_as_it_is(tmp_path: Path) -> None:
    kept = tmp_path / "kept.txt"
    kept.write_text("mine", encoding="utf-8")

    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path)])

    assert stopped.value.code == 2
    assert list(tmp_path.iterdir()) == [kept]

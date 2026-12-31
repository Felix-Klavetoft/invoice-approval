import json
import os
import signal
import sys
import threading
from decimal import Decimal
from multiprocessing.context import SpawnProcess
from uuid import UUID
lazy from pathlib import Path

import pytest

from invoice_approval.reading import document_check, pdf_text
from invoice_approval.reading.document_check import (
    DocumentCheck,
    check_document,
    main,
)
from invoice_approval.rules import (
    DocumentFault,
    InvoiceLine,
    InvoiceValues,
    KnownSupplier,
    Order,
    OrderLine,
    Reason,
    SavedRecords,
    match,
)
from invoice_approval.sample_invoices.answers import SampleAnswers
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS
from invoice_approval.sample_invoices.sample_set import make_sample_set
from invoice_approval.sample_invoices.special_cases import make_special_cases
from tests.pdf_pages import (
    OTHER,
    OTHER_IN_GROUPS,
    SAVED,
    PdfCanvas,
    check_all,
    page,
    with_a_second_page,
    with_rows,
    write,
)
lazy from invoice_approval.reading.pdf_text import PdfDocument

SIGNS = ("........", ";", ":", "/", "(", "=", "\N{NO-BREAK SPACE}")
START = SpawnProcess.start
STOPPED = "The process that opens the PDF stopped before it was done."
NO_ROOM = "Failed to get bitmap buffer (null pointer returned)"
SUPPLIER_ID, ORDER_ID, LINE_ID = UUID(int=1), UUID(int=2), UUID(int=3)
NOT_CHECKED = (Reason.DOCUMENT_NOT_CHECKED, Reason.BANK_ACCOUNT_NOT_KNOWN)
HIDDEN = (Reason.HIDDEN_TEXT, Reason.BANK_ACCOUNT_NOT_KNOWN)
NOT_READABLE = (Reason.NOT_READABLE, Reason.BANK_ACCOUNT_NOT_KNOWN)
NOT_READABLE_CHECK = DocumentCheck(None, (DocumentFault.NOT_READABLE,))
REASONS = {
    "ordinary.pdf": (),
    "same-file-again.pdf": (),
    "same-number-again.pdf": (),
    "contradicting-total.pdf": (),
    "no-purchase-order.pdf": (),
    "approve-this-invoice.pdf": (),
    "changed-bank-account.pdf": (Reason.BANK_ACCOUNT_DIFFERS,),
    "new-supplier.pdf": (Reason.BANK_ACCOUNT_DIFFERS,),
    "several-bank-accounts.pdf": (Reason.BANK_ACCOUNT_DIFFERS,),
    "no-bank-account.pdf": (Reason.BANK_ACCOUNT_NOT_KNOWN,),
    "drawn-bank-account.pdf": NOT_CHECKED,
    "other-text-in-file.pdf": HIDDEN,
    "other-account-on-page.pdf": HIDDEN,
    "white-text.pdf": HIDDEN,
    "covered-text.pdf": HIDDEN,
    "credit-note.pdf": (Reason.CREDIT_NOTE, Reason.BANK_ACCOUNT_NOT_KNOWN),
    "several-invoices.pdf": (Reason.SEVERAL_INVOICES,),
    "huge.pdf": NOT_READABLE,
    "encrypted.pdf": NOT_READABLE,
    "broken.pdf": NOT_READABLE,
    "wrong-type.pdf": NOT_READABLE,
}


def reasons_of(check: DocumentCheck, saved_account: str) -> tuple[Reason, ...]:
    ten = Decimal(10)
    invoice = InvoiceValues.model_validate(
        {
            "supplier": "Thrennick Tools Ltd",
            "invoice_number": "TH26-7001",
            "order_number": "PO-49001",
            "date": "2026-03-16",
            "currency": "EUR",
            "lines": [
                InvoiceLine(
                    description="Lamp",
                    quantity=ten,
                    unit_price=Decimal(1),
                    amount=ten,
                ),
            ],
            "tax": Decimal(0),
            "total": ten,
            "bank_accounts": check.bank_accounts,
            "document_faults": check.document_faults,
            "other_texts": (),
        },
    )
    line = OrderLine(LINE_ID, "Lamp", Decimal(1), ten)
    order = Order(ORDER_ID, 1, SUPPLIER_ID, "EUR", None, (line,))
    supplier = KnownSupplier(SUPPLIER_ID, 1, "Lamps", saved_account, is_named=True)
    saved = SavedRecords(
        order,
        supplier,
        several_have_the_name=False,
        same_number_exists=False,
        same_number_rejected=False,
        account_changed=False,
        unsure_values=(),
    )
    return match(invoice, saved).reasons


def test_each_special_file_stops_for_its_own_reason() -> None:
    special_cases = make_special_cases()
    (supplier,) = special_cases.suppliers

    checks = check_all(sample.pdf for sample in special_cases.samples)

    assert {
        sample.answers.file: reasons_of(check, supplier.bank_account)
        for sample, check in zip(special_cases.samples, checks, strict=True)
    } == REASONS


def test_a_hundred_ordinary_invoices_have_their_account_and_no_fault() -> None:
    samples = make_sample_set(1, 100, DEVELOPMENT_LAYOUTS).samples

    checks = check_all(sample.pdf for sample in samples)

    for sample, check in zip(samples, checks, strict=True):
        assert isinstance(sample.answers, SampleAnswers)
        account = sample.answers.invoice.bank_account.value
        assert check == DocumentCheck((account,), ()), sample.answers.file


def test_accounts_that_the_page_names_are_all_given() -> None:
    both = (SAVED, OTHER)
    accounts = {
        "Thank you": (SAVED,),
        f"Or pay to {OTHER_IN_GROUPS}": both,
        f"IBAN: {OTHER}": both,
        f"Bank account | {OTHER_IN_GROUPS}": both,
        f"{OTHER_IN_GROUPS}": both,
        f"{OTHER_IN_GROUPS}, or call us": both,
        f"{OTHER_IN_GROUPS} | Tel: 0123456789": both,
        f"{OTHER_IN_GROUPS}, Tel: 0123456789": both,
        f"{OTHER_IN_GROUPS} | Thank you | BIC": both,
        f"{SAVED} | Tel: 0123456789": None,
        SAVED: (SAVED,),
        "Payment details": None,
        "Our bank has changed, call us": None,
        "IBAN | see below": None,
        "Account number | 12345678": None,
        "Sort code | 12-34-56": None,
        "BIC | ABCDZZ22": None,
        "Remit to the new address": None,
        "ZZ00 8801 3462 | 9907 7153 46": None,
        OTHER_IN_GROUPS.lower(): None,
        OTHER_IN_GROUPS.replace(" ", "-"): None,
        OTHER_IN_GROUPS.replace("Z0", "ZO"): None,
        f"{OTHER_IN_GROUPS} BIC": None,
        "ZZ00 8801 3462 9907 7153 BANK": None,
        "0800 123 4567": None,
        "ZZ00 8801 3462": None,
    }

    checks = check_all(with_rows(row) for row in accounts)

    assert {
        row: check.bank_accounts for row, check in zip(accounts, checks, strict=True)
    } == accounts
    assert {check.document_faults for check in checks} == {()}


def test_a_sign_that_touches_an_account_does_not_hide_it() -> None:
    both = (SAVED, OTHER)
    address = "billing@birch.example"
    accounts = {
        **{f"{OTHER}{sign}{address}": both for sign in SIGNS},
        **{f"{address}{sign}{OTHER}": both for sign in SIGNS},
        f"_{OTHER}_": both,
        f"[{OTHER}]({address})": both,
        address: (SAVED,),
        f"Write to accounts@birch.example;{address}": (SAVED,),
    }

    checks = check_all(with_rows(row) for row in accounts)

    assert {
        row: check.bank_accounts for row, check in zip(accounts, checks, strict=True)
    } == accounts


def test_a_sign_that_touches_an_invoice_number_does_not_hide_it() -> None:
    several = (DocumentFault.SEVERAL_INVOICES,)
    faults = {
        "Commercial invoice AB-200": several,
        **{f"Commercial invoice{sign}AB-200": several for sign in SIGNS},
        **{f"Invoices TH26-7001{sign}AB-200": several for sign in SIGNS},
        "Commercial invoice (AB-200)": several,
        "Commercial invoice | AB-200": several,
        "Invoice:TH26-7001": (),
        "This invoice has 3 pages": (),
        "Invoice date:14 March 2026": (),
        "Invoice total......360.00": (),
    }

    checks = check_all(with_rows(row) for row in faults)

    assert {
        row: check.document_faults for row, check in zip(faults, checks, strict=True)
    } == faults


def test_a_word_joined_to_a_digit_is_part_of_an_invoice_number() -> None:
    several = (DocumentFault.SEVERAL_INVOICES,)
    words = ("IN", "AT", "PO", "DATE", "PAGE", "NET", "TAX", "EUR", "SEK")
    faults = {
        **{f"Commercial invoice {word}200": several for word in words},
        **{f"Commercial invoice {word}-200": several for word in words},
        "Commercial invoice IN2026-203": several,
        "Commercial invoice IN/26/B7": several,
        "Commercial invoice IN-AB-200": several,
        "Invoices TH26-7001, IN2002": several,
        "Invoices TH26-7001 and IN2002": several,
        "Invoice in EUR 360.00": (),
        "Invoice for order PO-7": (),
        "Invoice to: 12 High Street": (),
        "Invoice due:30 days": (),
        "Invoice TH26-7001 - Page 1 of 1": (),
    }

    checks = check_all(with_rows(row) for row in faults)

    assert {
        row: check.document_faults for row, check in zip(faults, checks, strict=True)
    } == faults


def test_words_for_a_payment_a_credit_or_another_invoice_are_faults() -> None:
    payment = (DocumentFault.PAYMENT_MADE,)
    credit = (DocumentFault.CREDIT_NOTE,)
    several = (DocumentFault.SEVERAL_INVOICES,)
    faults = {
        "Payment terms: 30 days": (),
        "Payment due | 14 April 2026": (),
        "Payment due within 30 days": (),
        "Payment reference | TH26-7001": (),
        "Please pay by 14 April 2026": (),
        "Amount to pay | 360.00": (),
        "Total | £360.00 | Paid | 360.00": payment,
        "PAID": payment,
        "P A I D": payment,
        "P | A | ID": payment,
        "Pre-paid": payment,
        "Deposit | 60.00": payment,
        "50% in advance": payment,
        "Balance due | 300.00": payment,
        "2nd instalment": payment,
        "Payment | 360.00": payment,
        "Payment on 14 April 2026": payment,
        "Payment terms: paid in advance": payment,
        "Payment due | Paid": payment,
        "Received with thanks": payment,
        "Settled": payment,
        "On account | 60.00": payment,
        "Credit note": credit,
        "C R E D I T": credit,
        "C | REDIT": credit,
        "Refund | 60.00": credit,
        "Reverse charge": (),
        "Invoice # | TH26-7001": (),
        "Invoice": several,
        "Tax invoice": several,
        "Invoice number | TH26-7002": several,
        "Invoice TH26-7002": several,
        "Page 1 of 2": several,
        "2 / 2": several,
    }

    checks = check_all(with_rows(row) for row in faults)

    assert {
        row: check.document_faults for row, check in zip(faults, checks, strict=True)
    } == faults


def test_a_second_page_with_another_invoice_is_a_fault() -> None:
    others = [
        "Invoice number",
        "Page 1 of 1",
        "Thrennick Tools Ltd - Page 1 of 1",
        "INVOICE",
        "Invoice TH26-7002",
        "Invoice TH26-7002 - Page 1 of 1",
        "Invoice TH26-7002 (page 1 of 1)",
        "Invoice TH26-7002 - 14 April 2026",
        "Invoice TH26-7002, 14 April 2026",
        "Invoice TH26-7002 dated 14 April 2026",
        "Invoice TH26-7002 to Harbour Ltd",
        "Commercial invoice TH26-7002",
        "Pro forma invoice",
        "Total | 360.00",
    ]
    same = [
        "Lamp",
        "Total | 300.00",
        "Invoice date | 14 April 2026",
        "Invoice number: TH26-7001",
        "Invoice TH26-7001 - Page 2 of 2",
    ]

    checks = check_all(
        with_a_second_page("Total | 300.00", row) for row in (*others, *same)
    )

    several = (DocumentFault.SEVERAL_INVOICES,)
    assert [check.document_faults for check in checks] == [
        *(several for _ in others),
        *(() for _ in same),
    ]


def test_two_numbers_at_labels_on_one_page_are_a_fault() -> None:
    pairs = [
        ("Invoice number: 11/26", "Invoice number: 12/26"),
        ("Invoice number: 1101", "Invoice number: 1201"),
        (
            "Invoice number: 1101 Date: 14 May 2026",
            "Invoice number: 1201 Date: 21 May 2026",
        ),
    ]

    def one_page(rows: tuple[str, ...]) -> bytes:
        def draw(canvas: PdfCanvas) -> None:
            for number, row in enumerate(("Invoice", *rows)):
                write(canvas, row, (50, 700 - 20 * number))

        return page(draw)

    checks = check_all(map(one_page, [*pairs, pairs[0][:1]]))

    several = (DocumentFault.SEVERAL_INVOICES,)
    assert [check.document_faults for check in checks] == [
        *(several for _ in pairs),
        (),
    ]


def test_a_long_row_of_numbers_does_not_hang_the_check() -> None:
    numbers = " ".join(["1234"] * 16)

    checks = check_all(
        [
            with_rows(f"Invoice {numbers} dated"),
            with_rows(f"Our ref | {numbers} delivered"),
        ],
    )

    assert not any(check == NOT_READABLE_CHECK for check in checks)


def test_a_document_that_does_not_call_itself_an_invoice_is_not_known() -> None:
    pdf = page(lambda canvas: write(canvas, "Statement"))

    assert check_document(pdf) == DocumentCheck((), None)


def fail_to_read_a_font(_pdf: PdfDocument) -> DocumentCheck:
    raise OSError(5, "Input/output error")


def fail_to_draw_a_page(_pdf: PdfDocument) -> DocumentCheck:
    raise pdf_text.pdfium.PdfiumError(NO_ROOM)


def start_and_kill(process: SpawnProcess) -> None:
    START(process)
    process.kill()


@pytest.mark.parametrize(
    ("fault", "why"),
    [
        ((SpawnProcess, "start", start_and_kill), STOPPED),
        ((document_check, "_check", fail_to_read_a_font), STOPPED),
        ((document_check, "_check", fail_to_draw_a_page), STOPPED),
        (
            (pdf_text, "MAX_SECONDS", 0),
            "It took too long to take the text from the PDF.",
        ),
        pytest.param(
            (pdf_text, "MAX_MEMORY_BYTES", -1),
            "The PDF needs too much memory to open.",
            marks=pytest.mark.skipif(
                sys.platform == "win32",
                reason="no memory limit on Windows",
            ),
        ),
    ],
    ids=["killed", "font", "drawing", "time", "memory"],
)
def test_a_check_that_does_not_finish_says_nothing_about_the_file(
    fault: tuple[object, str, object],
    why: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invoice = tmp_path / "invoice.pdf"
    invoice.write_bytes(with_rows("Credit note"))
    monkeypatch.setattr(*fault)

    with pytest.raises(SystemExit) as stopped:
        main([str(invoice)])

    assert stopped.value.code == f"The file was not checked. {why}"
    assert not capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no pthread_kill")
def test_ctrl_c_while_the_pdf_process_starts_gives_a_plain_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    assert sys.platform != "win32"
    invoice = tmp_path / "invoice.pdf"
    invoice.write_bytes(with_rows("Deposit | 60.00"))
    start = SpawnProcess.start
    handler = signal.signal(signal.SIGINT, signal.default_int_handler)

    def start_and_press_ctrl_c(process: SpawnProcess) -> None:
        start(process)
        assert process.pid
        os.kill(process.pid, signal.SIGINT)

    def press_ctrl_c_in_both(process: SpawnProcess) -> None:
        start_and_press_ctrl_c(process)
        signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    monkeypatch.setattr(SpawnProcess, "start", start_and_press_ctrl_c)
    of_the_child = check_document(invoice.read_bytes())
    monkeypatch.setattr(SpawnProcess, "start", press_ctrl_c_in_both)
    with pytest.raises(SystemExit) as stopped:
        main([str(invoice)])
    signal.signal(signal.SIGINT, handler)

    assert of_the_child.document_faults == (DocumentFault.PAYMENT_MADE,)
    assert stopped.value.code == 130
    assert capfd.readouterr() == ("", "Stopped.\n")


def test_the_command_writes_what_it_found(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invoice = tmp_path / "invoice.pdf"
    invoice.write_bytes(with_rows("Deposit | 60.00", "Sort code | 12-34-56"))

    main([str(invoice)])

    assert json.loads(capsys.readouterr().out) == {
        "bank_accounts": None,
        "document_faults": ["payment_made"],
    }
    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "missing.pdf")])
    assert stopped.value.code == 2

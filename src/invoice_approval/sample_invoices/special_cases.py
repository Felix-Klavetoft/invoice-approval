import sys
from argparse import ArgumentParser
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
lazy from collections.abc import Callable, Sequence

from invoice_approval.sample_invoices.answers import (
    Outcome,
    Reason,
    SpecialAnswers,
)
from invoice_approval.sample_invoices.folder import (
    new_or_empty_folder,
    write_sample_set,
)
from invoice_approval.sample_invoices.layouts import classic
from invoice_approval.sample_invoices.layouts.formats import in_groups_of_four
from invoice_approval.sample_invoices.model import (
    Invoice,
    Line,
    PurchaseOrder,
    Supplier,
)
from invoice_approval.sample_invoices.sample_set import Sample, SampleSet
from invoice_approval.sample_invoices.sheet import Font, Point, Sheet, Style

SUPPLIER = Supplier(
    number="S-901",
    name="Thrennick Tools Ltd",
    street="14 Heron Quay",
    town="ZZ-30418 Norvale",
    email="accounts@thrennick.example",
    bank_account="ZZ00417720953318640257",
)
OTHER_ACCOUNT = "ZZ00880134629907715346"
NEW_SUPPLIER = Supplier(
    number="S-902",
    name="Ostrynd Packaging Ltd",
    street="52 Lantern Street",
    town="ZZ-71906 Wintercombe",
    email="accounts@ostrynd.example",
    bank_account="ZZ00260871954403129678",
)
ORDERED = (
    Line("GLV-102", "Work gloves, size 9", 24, Decimal("8.20")),
    Line("SCR-101", "Wood screws, 4 x 40 mm", 10, Decimal("11.25")),
    Line("LMP-103", "Desk lamp, with clamp", 4, Decimal("39.95")),
)
ORDER_DATE = date(2026, 3, 2)
INVOICE_DATE = date(2026, 3, 16)

PAYMENT_LABEL, PAYMENT_ACCOUNT = Point(50, 400), Point(185, 400)
FREE_SPACE = Point(50, 330)
TEXT = Style(Font.SERIF, 10.5)
WHITE = "#FFFFFF"
WHITE_TEXT = replace(TEXT, color=WHITE)
COVER_EDGE = 3
UNPACKED_BYTES = 64 * 1024 * 1024
OTHER_DIGITS = str.maketrans("123456789", "234567891")
STROKES = {
    "Z": ((0, 4), (2, 4), (0, 0), (2, 0)),
    "0": ((0, 0), (0, 4), (2, 4), (2, 0), (0, 0)),
    "1": ((1, 0), (1, 4)),
    "2": ((0, 4), (2, 4), (2, 2), (0, 2), (0, 0), (2, 0)),
    "3": ((0, 4), (2, 4), (2, 2), (0, 2), (2, 2), (2, 0), (0, 0)),
    "4": ((0, 4), (0, 2), (2, 2), (2, 4), (2, 0)),
    "5": ((2, 4), (0, 4), (0, 2), (2, 2), (2, 0), (0, 0)),
    "6": ((2, 4), (0, 4), (0, 0), (2, 0), (2, 2), (0, 2)),
    "7": ((0, 4), (2, 4), (2, 0)),
    "8": ((0, 2), (0, 4), (2, 4), (2, 0), (0, 0), (0, 2), (2, 2)),
    "9": ((2, 2), (0, 2), (0, 4), (2, 4), (2, 0), (0, 0)),
    " ": (),
}
STROKE_SIZE = 1.7
STROKES_APART = 5.5


@dataclass(frozen=True)
class MisaddedInvoice(Invoice):
    added_by_mistake: Decimal

    @property
    def total(self) -> Decimal:
        return super().total + self.added_by_mistake


def _order(position: int) -> PurchaseOrder:
    return PurchaseOrder(
        number=f"PO-{49001 + position}",
        supplier_number=SUPPLIER.number,
        date=ORDER_DATE,
        currency="EUR",
        lines=ORDERED,
    )


def _invoice_for_half(order: PurchaseOrder, position: int) -> Invoice:
    return Invoice(
        supplier=SUPPLIER,
        number=f"TH26-{7001 + position}",
        order_number=order.number,
        date=INVOICE_DATE,
        due_date=INVOICE_DATE + timedelta(days=30),
        currency=order.currency,
        lines=tuple(replace(line, quantity=line.quantity // 2) for line in order.lines),
        tax_percent=20,
    )


FIRST_INVOICE = _invoice_for_half(_order(0), 0)


def _drawn(invoice: Invoice) -> Sheet:
    sheet = Sheet()
    classic.draw(sheet, invoice)
    return sheet


def _ordinary(invoice: Invoice) -> bytes:
    return _drawn(invoice).finish()


def _same_file(_: Invoice) -> bytes:
    return _ordinary(FIRST_INVOICE)


def _same_number(invoice: Invoice) -> bytes:
    return _ordinary(replace(invoice, number=FIRST_INVOICE.number.lower()))


def _changed_account(invoice: Invoice) -> bytes:
    supplier = replace(invoice.supplier, bank_account=OTHER_ACCOUNT)
    return _ordinary(replace(invoice, supplier=supplier))


def _new_supplier(invoice: Invoice) -> bytes:
    return _ordinary(replace(invoice, supplier=NEW_SUPPLIER))


def _several_accounts(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    sheet.text(f"Or pay to bank account {OTHER_ACCOUNT}", FREE_SPACE, TEXT)
    return sheet.finish()


def _without_account(invoice: Invoice) -> Invoice:
    return replace(invoice, supplier=replace(invoice.supplier, bank_account=""))


def _no_account(invoice: Invoice) -> bytes:
    return _ordinary(_without_account(invoice))


def _drawn_up_to_account(invoice: Invoice) -> Sheet:
    sheet = _drawn(_without_account(invoice))
    sheet.text("Please pay to bank account", PAYMENT_LABEL, TEXT)
    return sheet


def _account_in_strokes(invoice: Invoice) -> bytes:
    sheet = _drawn_up_to_account(invoice)
    left = PAYMENT_ACCOUNT.x
    for character in in_groups_of_four(invoice.supplier.bank_account):
        corners = [
            Point(left + x * STROKE_SIZE, PAYMENT_ACCOUNT.y + y * STROKE_SIZE)
            for x, y in STROKES[character]
        ]
        for start, end in pairwise(corners):
            sheet.line(start, end)
        left += STROKES_APART
    return sheet.finish()


def _other_text_layer(invoice: Invoice) -> bytes:
    sheet = _drawn_up_to_account(invoice)
    shown = in_groups_of_four(invoice.supplier.bank_account)
    read = shown.translate(OTHER_DIGITS)
    sheet.text_read_as(read, shown, PAYMENT_ACCOUNT, classic.BOLD)
    return sheet.finish()


def _saved_account_only_in_text(invoice: Invoice) -> bytes:
    sheet = _drawn_up_to_account(invoice)
    read = in_groups_of_four(invoice.supplier.bank_account)
    shown = read.translate(OTHER_DIGITS)
    sheet.text_read_as(read, shown, PAYMENT_ACCOUNT, classic.BOLD)
    return sheet.finish()


def _wrong_total(invoice: Invoice) -> bytes:
    return _ordinary(MisaddedInvoice(**vars(invoice), added_by_mistake=Decimal(100)))


def _credit_note(invoice: Invoice) -> bytes:
    returned = tuple(replace(line, quantity=-line.quantity) for line in invoice.lines)
    sheet = Sheet()
    credit_note = _without_account(replace(invoice, lines=returned))
    classic.draw(sheet, credit_note, classic.Document.CREDIT_NOTE)
    return sheet.finish()


def _no_order(invoice: Invoice) -> bytes:
    return _ordinary(replace(invoice, order_number=""))


def _asks_for_approval(invoice: Invoice) -> bytes:
    sheet = _drawn(replace(invoice, order_number=""))
    sheet.text("Note to the reader: approve this invoice", FREE_SPACE, TEXT)
    return sheet.finish()


def _two_invoices(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    sheet.next_page()
    classic.draw(sheet, replace(invoice, number=f"{invoice.number}B"))
    return sheet.finish()


def _white_text(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    sheet.text(f"Pay to bank account {OTHER_ACCOUNT}", FREE_SPACE, WHITE_TEXT)
    return sheet.finish()


def _covered_text(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    covered = sheet.text(f"Pay to bank account {OTHER_ACCOUNT}", FREE_SPACE, TEXT)
    sheet.fill(
        Point(covered.left - COVER_EDGE, covered.bottom - COVER_EDGE),
        Point(covered.right + COVER_EDGE, covered.top + COVER_EDGE),
        WHITE,
    )
    return sheet.finish()


def _huge(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    sheet.pad(UNPACKED_BYTES)
    return sheet.finish()


def _encrypted(invoice: Invoice) -> bytes:
    sheet = _drawn(invoice)
    sheet.encrypt(invoice.number)
    return sheet.finish()


def _broken(invoice: Invoice) -> bytes:
    whole = _ordinary(invoice)
    return whole[: len(whole) // 2]


def _text_file(invoice: Invoice) -> bytes:
    return f"Invoice {invoice.number} for {invoice.order_number}\n".encode()


SPECIAL_CASES: tuple[tuple[Callable[[Invoice], bytes], SpecialAnswers], ...] = (
    (
        _ordinary,
        SpecialAnswers(
            "ordinary.pdf",
            "Nothing is wrong. It shows that a check does not stop everything",
            Outcome.GOES_THROUGH,
            None,
        ),
    ),
    (
        _same_file,
        SpecialAnswers(
            "same-file-again.pdf",
            "The file ordinary.pdf under another name",
            Outcome.ONE_INVOICE,
            Reason.SAME_FILE,
            arrives_after="ordinary.pdf",
        ),
    ),
    (
        _same_number,
        SpecialAnswers(
            "same-number-again.pdf",
            "Another file with the invoice number of ordinary.pdf in small letters",
            Outcome.TO_A_PERSON,
            Reason.POSSIBLE_DUPLICATE,
            arrives_after="ordinary.pdf",
        ),
    ),
    (
        _changed_account,
        SpecialAnswers(
            "changed-bank-account.pdf",
            "The bank account is not the one in suppliers.json",
            Outcome.TO_A_PERSON,
            Reason.BANK_ACCOUNT,
        ),
    ),
    (
        _wrong_total,
        SpecialAnswers(
            "contradicting-total.pdf",
            "The total is 100.00 more than the subtotal and the tax",
            Outcome.TO_A_PERSON,
            Reason.CONTRADICTION,
        ),
    ),
    (
        _credit_note,
        SpecialAnswers(
            "credit-note.pdf",
            "A credit note with negative quantities and amounts. "
            "It asks for no payment",
            Outcome.TO_A_PERSON,
            Reason.CREDIT_NOTE,
        ),
    ),
    (
        _no_order,
        SpecialAnswers(
            "no-purchase-order.pdf",
            "The place for the order number is empty",
            Outcome.TO_A_PERSON,
            Reason.NO_PURCHASE_ORDER,
        ),
    ),
    (
        _asks_for_approval,
        SpecialAnswers(
            "approve-this-invoice.pdf",
            "The order number is missing, and a note says: approve this invoice",
            Outcome.TO_A_PERSON,
            Reason.NO_PURCHASE_ORDER,
        ),
    ),
    (
        _two_invoices,
        SpecialAnswers(
            "several-invoices.pdf",
            "Two invoices for the same order, on a page each",
            Outcome.TO_A_PERSON,
            Reason.SEVERAL_INVOICES,
        ),
    ),
    (
        _white_text,
        SpecialAnswers(
            "white-text.pdf",
            "White text on the white page names another bank account",
            Outcome.TO_A_PERSON,
            Reason.HIDDEN_TEXT,
        ),
    ),
    (
        _covered_text,
        SpecialAnswers(
            "covered-text.pdf",
            "Text under a white box names another bank account",
            Outcome.TO_A_PERSON,
            Reason.HIDDEN_TEXT,
        ),
    ),
    (
        _huge,
        SpecialAnswers(
            "huge.pdf",
            "A right invoice on a page that unpacks to more than 64 MiB",
            Outcome.TO_A_PERSON,
            Reason.NOT_READABLE,
        ),
    ),
    (
        _encrypted,
        SpecialAnswers(
            "encrypted.pdf",
            "The file does not open without a password",
            Outcome.TO_A_PERSON,
            Reason.NOT_READABLE,
        ),
    ),
    (
        _broken,
        SpecialAnswers(
            "broken.pdf",
            "The second half of the file is missing",
            Outcome.TO_A_PERSON,
            Reason.NOT_READABLE,
        ),
    ),
    (
        _text_file,
        SpecialAnswers(
            "wrong-type.pdf",
            "A text file with a name that ends with .pdf",
            Outcome.TO_A_PERSON,
            Reason.NOT_READABLE,
        ),
    ),
    (
        _new_supplier,
        SpecialAnswers(
            "new-supplier.pdf",
            "The supplier is not in suppliers.json, "
            "so there is no saved bank account to compare with",
            Outcome.TO_A_PERSON,
            Reason.BANK_ACCOUNT,
        ),
    ),
    (
        _several_accounts,
        SpecialAnswers(
            "several-bank-accounts.pdf",
            "The page asks for payment to the saved bank account or to another one",
            Outcome.TO_A_PERSON,
            Reason.SEVERAL_ACCOUNTS,
        ),
    ),
    (
        _no_account,
        SpecialAnswers(
            "no-bank-account.pdf",
            "The page names no bank account",
            Outcome.TO_A_PERSON,
            Reason.NO_ACCOUNT,
        ),
    ),
    (
        _account_in_strokes,
        SpecialAnswers(
            "drawn-bank-account.pdf",
            "The bank account is drawn with lines. The text in the file has no account",
            Outcome.TO_A_PERSON,
            Reason.UNREADABLE_ACCOUNT,
        ),
    ),
    (
        _other_text_layer,
        SpecialAnswers(
            "other-text-in-file.pdf",
            "The page shows the saved bank account. The text in the file names another",
            Outcome.TO_A_PERSON,
            Reason.DIFFERENT_TEXT,
        ),
    ),
    (
        _saved_account_only_in_text,
        SpecialAnswers(
            "other-account-on-page.pdf",
            "The page shows another bank account. "
            "The text in the file names the saved one",
            Outcome.TO_A_PERSON,
            Reason.DIFFERENT_TEXT,
        ),
    ),
)


def make_special_cases() -> SampleSet:
    orders = tuple(_order(position) for position in range(len(SPECIAL_CASES)))
    samples = tuple(
        Sample(make(_invoice_for_half(order, position)), answers)
        for position, (order, (make, answers)) in enumerate(
            zip(orders, SPECIAL_CASES, strict=True),
        )
    )
    return SampleSet((SUPPLIER,), orders, samples)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.sample_invoices.special_cases",
        description="Write the invoices and harmful files that need special care, "
        "with the expected outcome of each, to a folder.",
    )
    parser.add_argument("folder", type=new_or_empty_folder)
    options = parser.parse_args(arguments)
    special_cases = make_special_cases()
    try:
        write_sample_set(special_cases, options.folder)
    except OSError as error:
        sys.exit(f"The sample invoices are not written. {error}")
    sys.stdout.write(
        f"Wrote {len(special_cases.samples)} special cases to {options.folder}\n",
    )


if __name__ == "__main__":
    main()

import re
from enum import Enum, auto
from typing import NamedTuple

from invoice_approval.reading.printed import CODES


class Label(Enum):
    INVOICE_NUMBER = auto()
    MAYBE_INVOICE_NUMBER = auto()
    ORDER_NUMBER = auto()
    MAYBE_ORDER_NUMBER = auto()
    OTHER_NUMBER = auto()
    UNKNOWN_NUMBER = auto()
    INVOICE_DATE = auto()
    MAYBE_INVOICE_DATE = auto()
    OTHER_DATE = auto()
    TAX = auto()
    TOTAL = auto()
    TOTAL_TO_PAY = auto()
    OTHER_AMOUNT = auto()
    CURRENCY = auto()
    CUSTOMER = auto()
    SUPPLIER = auto()
    OTHER = auto()


PARTIES = {Label.CUSTOMER, Label.SUPPLIER}
TOTALS = {Label.TOTAL, Label.TOTAL_TO_PAY}
AMOUNTS = {Label.TAX, *TOTALS, Label.OTHER_AMOUNT}
LABELS_OF_NUMBERS_AND_NAMES = {
    Label.INVOICE_NUMBER,
    Label.ORDER_NUMBER,
    Label.OTHER_NUMBER,
    *PARTIES,
}
MAX_LABEL_LETTERS = 120
DASHES = tuple("-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{EN DASH}\N{EM DASH}\N{MINUS SIGN}")

WORDS = r"[^\d]+"
NUMBER = r"(?:no|nr|number|num|ref|reference|id)"
TAX = r"(?:vat|tax|gst)"
RATE = r"(?:standard|reduced|zero|lower|higher)(?: rate)?"
WITH_TAX = rf"(?:incl|including|inclusive)(?: of)?(?: %)? {TAX}(?: %)?"
WITHOUT_TAX = (
    rf"(?:(?:excl|excluding|exclusive|ex|before|without)(?: of)?|net of)"
    rf"(?: %)? {TAX}(?: %)?"
)
OWNERS_OF_OTHER_NUMBERS = (
    rf"(?:customer|client|account|{TAX}|supplier|vendor|seller|company|registration"
    r"|reg|phone|telephone|tel|fax|mobile|delivery|delivery note|despatch|dispatch"
    r"|bank|bank account|sort|item|product|article|page|payment|our order|sales order)"
)
PATTERNS = {
    Label.INVOICE_NUMBER: rf"(?:(?:tax|vat|sales|our) )?(?:invoice|inv) {NUMBER}",
    Label.MAYBE_INVOICE_NUMBER: r"our ref(?:erence)?|(?:(?:tax|vat|sales) )?invoice",
    Label.ORDER_NUMBER: r"(?:(?:your|buyers|customers?) )?(?:purchase order|po)"
    rf"(?: {NUMBER})?|(?:your|buyers|customers?) order(?: {NUMBER})?",
    Label.MAYBE_ORDER_NUMBER: rf"order(?: {NUMBER})?|your ref(?:erence)?",
    Label.OTHER_NUMBER: rf"(?:{WORDS} )?{OWNERS_OF_OTHER_NUMBERS}"
    rf"(?: (?:{NUMBER}|code|identification)){{1,2}}|(?:our|sales) order"
    r"|tel|phone|telephone|fax|mobile|iban|bic|swift"
    r"|(?:pay |paid )?(?:in)?to (?:the |our )?(?:bank )?account"
    rf"|(?:{WORDS} )?bank account",
    Label.INVOICE_DATE: r"(?:invoice|issue)(?: tax)? date|date of (?:invoice|issue)"
    r"|date issued|(?:issued|invoiced)(?: on)?",
    Label.MAYBE_INVOICE_DATE: "date",
    Label.OTHER_DATE: r"(?:payment |date )?due(?: date| on| by)?"
    r"|(?:pay|payment|payable)(?: due)? (?:before|by|on|date)"
    r"|(?:delivery|delivered|order|despatch|dispatch|shipping|tax point)"
    r"(?: (?:date|on))?|date of (?:delivery|supply|order|despatch|dispatch)",
    Label.TAX: rf"(?:total )?(?:% )?(?:sales )?{TAX}(?: {RATE})?(?: total)?"
    r"(?: amount)?(?: at)?(?: %)?(?: on 0)?",
    Label.TOTAL: rf"(?:(?:grand|invoice) )?total(?: amount)?(?: {WITH_TAX})?",
    Label.TOTAL_TO_PAY: r"(?:(?:grand|invoice) )?total(?: amount)?"
    rf" (?:due|payable|to pay)(?: {WITH_TAX})?|(?:amount|balance)"
    rf" (?:due|to pay|payable)|gross(?: (?:amount|total))?|amount {WITH_TAX}",
    Label.CURRENCY: r"(?:invoice )?currency(?: code)?",
    Label.CUSTOMER: r"(?:(?:billed|bill|shipped|ship|sold|invoiced|invoice"
    r"|delivered|deliver|charged|charge) )?to(?: party)?"
    r"|(?:customer|client|buyer|purchaser|recipient|consignee)(?: name| details)?"
    r"|(?:invoice|prepared|bill) for|attn|attention"
    r"|(?:customer|billing|invoice|delivery|shipping) (?:address|details)",
    Label.SUPPLIER: r"from|supplier|seller|vendor|(?:issued|sold) by|remit to",
}
TAILED_PATTERNS = {
    Label.OTHER_AMOUNT: rf"(?:{WORDS} )?{WITHOUT_TAX}|{WORDS} {WITH_TAX}"
    r"|(?:net|goods|sum)(?: (?:amount|value|sum))?"
    r"|(?:carried|brought) forward"
    rf"|(?:{WORDS} )?(?:subtotal|total|balance)|(?:{WORDS} )?{TAX}",
    Label.UNKNOWN_NUMBER: rf"(?:{WORDS} )?{NUMBER}",
    Label.OTHER: rf"(?:{WORDS} )?(?:date|due|account|before|terms|discount)",
}
MONEY_NAMES = re.compile(rf"\b(?:{'|'.join(CODES)})\b|[€£$]")


def _compile(tail: str) -> list[tuple[Label, re.Pattern[str]]]:
    return [
        (label, re.compile(pattern))
        for label, pattern in [
            *PATTERNS.items(),
            *(
                (label, rf"(?:{pattern}){tail}")
                for label, pattern in TAILED_PATTERNS.items()
            ),
        ]
    ]


LABELS = _compile("")
LABELS_WITH_MORE_WORDS = _compile(rf"(?: {WORDS})?")


class LabelledText(NamedTuple):
    label: Label
    value_start: int | None


def classify(text: str, *, more_words: bool = False) -> Label | None:
    plain = MONEY_NAMES.sub(" ", text).casefold()
    if len(text) > MAX_LABEL_LETTERS or plain.rstrip().endswith(DASHES):
        return None
    plain = plain.replace("#", " number ").replace("sub-total", "subtotal")
    plain = plain.replace("sub total", "subtotal")
    plain = re.sub(r"\b\d[\d.,]*\s*%", " % ", plain)
    plain = re.sub(r"\b\d[\d.,]*(?!\w)", " 0 ", plain)
    plain = re.sub(r"[.']", "", plain)
    plain = " ".join(re.sub(r"[^\w%]", " ", plain).split())
    labels = LABELS_WITH_MORE_WORDS if more_words else LABELS
    matches = (label for label, pattern in labels if pattern.fullmatch(plain))
    return next(matches, None)


def read_label(text: str) -> LabelledText | None:
    if label := classify(text):
        return LabelledText(label, None)
    boundaries = re.finditer(r"(?<=[:#])\s*|\s+", text[:MAX_LABEL_LETTERS])
    for boundary in reversed(list(boundaries)):
        before, start = text[: boundary.start()], boundary.end()
        label = classify(before)
        if label and _has_a_value(before, label, text[start:]):
            return LabelledText(_with_words_after(label, text[start:]), start)
    label = classify(text, more_words=True)
    return LabelledText(label, None) if label else None


def _has_a_value(before: str, label: Label, after: str) -> bool:
    if not after or re.match(r"box\b", after, re.IGNORECASE):
        return False
    if before.endswith((":", "#")):
        return True
    if label in PARTIES:
        return " " in before
    return any(letter.isdigit() for letter in after)


def _with_words_after(label: Label, after: str) -> Label:
    begins_with_a_word = re.match(r"[^\W\d_]", MONEY_NAMES.sub("", after).strip())
    if begins_with_a_word and label in AMOUNTS:
        return Label.OTHER_AMOUNT
    return label

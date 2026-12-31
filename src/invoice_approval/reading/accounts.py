import re

from invoice_approval.reading.printed import find_dates
lazy from invoice_approval.reading.page import Document, Segment

ACCOUNT = re.compile(
    r"(?<![^\W_])(?=(?: ?[A-Z\d]){15})[A-Z]{2}\d{2}"
    r"(?:[A-Z0-9]{11,30}"
    r"|(?: [A-Z0-9]{4}){2,7}(?: (?=[A-Z]*\d)[A-Z0-9]{1,3}|(?<! [A-Z]{4})))"
    r"(?![^\W_]| ?[A-Z\d])",
)
PART_OF_AN_ACCOUNT = re.compile(
    r"(?<![^\W_])[^\W\d_]{2}\d{2}(?![^\W_]|-\d)|\d(?:[\W_]{0,3}\d){7}",
)
AMOUNT = re.compile(
    r"(?<![\w.,])(?:\d{1,7}|\d{1,3}(?:[.,]\d{3})+)[.,]\d\d(?![\w.,])",
)
EMAIL_ADDRESS = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+")
ACCOUNT_LABEL = re.compile(
    r"\b(?:accounts?|a/c|acct?|iban|bank\w*|bic|swift|sort code|routing|giro"
    r"|remit\w*|transfer\w*|wire|pay(?:able|ment)? (?:in)?to"
    r"|payment (?:details|instructions))\b",
    re.IGNORECASE,
)


def find_accounts(document: Document) -> tuple[str, ...] | None:
    accounts: dict[str, None] = {}
    labels: set[Segment] = set()
    explained: set[Segment | None] = set()
    has_a_part = False
    for segment in document.segments:
        text = segment.text
        has_a_part |= _has_part_of_an_account(ACCOUNT.sub("|", text))
        if ACCOUNT_LABEL.search(EMAIL_ADDRESS.sub(" ", text)):
            labels.add(segment)
        if found := ACCOUNT.findall(text):
            accounts |= dict.fromkeys(account.replace(" ", "") for account in found)
            explained |= {segment, document.left_of(segment), document.above(segment)}
    may_lack_one = has_a_part or not labels <= explained
    return None if may_lack_one and len(accounts) <= 1 else tuple(accounts)


def _has_part_of_an_account(text: str) -> bool:
    for start, end in reversed(find_dates(text)):
        text = f"{text[:start]}|{text[end:]}"
    return PART_OF_AN_ACCOUNT.search(AMOUNT.sub("|", text)) is not None

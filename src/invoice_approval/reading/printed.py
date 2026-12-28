import re
from datetime import date
from decimal import Decimal

CODES = (
    "AUD",
    "BGN",
    "BRL",
    "CAD",
    "CHF",
    "CNY",
    "CZK",
    "DKK",
    "EUR",
    "GBP",
    "HKD",
    "HUF",
    "INR",
    "JPY",
    "MXN",
    "NOK",
    "NZD",
    "PLN",
    "RON",
    "SEK",
    "SGD",
    "USD",
    "ZAR",
)
SIGNS = {"€": "EUR", "£": "GBP", "$": "USD", "US$": "USD"}

NUMBER = r"\d(?:[\d.,]*\d)?"
CURRENCY = rf"(?:{'|'.join(CODES)}|(?:US)?\$|[€£])"
MONEY = re.compile(rf"(?:{CURRENCY}\s?)?(?P<number>{NUMBER})(?:\s?{CURRENCY})?")
LOOKS_LIKE_MONEY = re.compile(rf"{NUMBER}|.*(?:\d[.,]\d\d(?!\d)|[€£$]\s?\d).*")
PERCENT = re.compile(r"\(?(\d[\d.,]*)\s*%\)?")
ENDS_WITH_MONEY = re.compile(r".*\d[.,]\d\d\W*")
HAS_CENTS = re.compile(r"\d[.,]\d\d(?!\d)")
PAGE_NUMBER = re.compile(
    r"(?:(?:page|sheet) )?\d+ ?(?:/|of) ?\d+|(?P<dash>\W) \d+ (?P=dash)",
    re.IGNORECASE,
)
DASH = r"[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{EN DASH}\N{EM DASH}\N{MINUS SIGN}]"
AMOUNT = rf"(?:[^\W\d_]{{0,3}}\s?[^\w\s.,()%]?\s?){NUMBER}"
LOST_SIGN = re.compile(
    rf"(?:.*\s)?{DASH}|\W*[()]\W*|(?:.*\d\s?)?CR\.?"
    rf"|\(\s?{AMOUNT}\s?\)|{AMOUNT}\s?{DASH}"
    r"|.*\bcredit (?:note|memo|invoice)\b.*",
    re.IGNORECASE,
)
SIGNED_AMOUNT = re.compile(
    rf"(?:^|[\s:(€£$]){DASH}\s?{AMOUNT}(?:\W*$|(?<=[.,]\d\d)(?!\d))"
    rf"|\(\s?{AMOUNT}(?<=[.,]\d\d)[^\w%]*\)|{HAS_CENTS.pattern}\s?(?:{DASH}|CR\b)"
    rf"|\bCR\.?\s?{AMOUNT}(?<=[.,]\d\d)(?!\d)|^CR\.?(?:\s|(?=\D)){MONEY.pattern}$",
    re.IGNORECASE,
)
DATES = re.compile(
    r"(?<![\w.,])(?:\d{4}[ ./-]\d{1,2}[ ./-]\d{1,2}"
    r"|\d{1,2}[ ./-](?:\d{1,2}|[^\W\d_]{3,9})[ ./,-]+(?:\d{4}|\d\d)"
    r"|[^\W\d_]{3,9} \d{1,2},? \d{4})(?!\w|[.,]\d)",
)
ENGLISH = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,4})?")
CONTINENTAL = re.compile(r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,4})?")
DATE_FORMS = (
    "%Y %m %d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d %m %Y",
    "%m %d %Y",
    "%d %B %y",
    "%d %b %y",
    "%d %m %y",
    "%m %d %y",
    "%y %m %d",
)


def read_number(text: str) -> frozenset[Decimal]:
    readings: set[Decimal] = set()
    if ENGLISH.fullmatch(text):
        readings.add(Decimal(text.replace(",", "")))
    if CONTINENTAL.fullmatch(text):
        readings.add(Decimal(text.replace(".", "").replace(",", ".")))
    return frozenset(readings)


def read_money(text: str) -> frozenset[Decimal]:
    found = MONEY.fullmatch(text.strip())
    return read_number(found["number"]) if found else frozenset()


def read_date(text: str) -> frozenset[date]:
    plain = " ".join(re.split(r"[\s,./-]+", text.strip()))
    readings: set[date] = set()
    for form in DATE_FORMS:
        try:
            readings.add(date.strptime(plain, form))
        except ValueError:
            continue
    return frozenset(readings)


def find_dates(text: str) -> list[tuple[int, int]]:
    return [found.span() for found in DATES.finditer(text) if read_date(found[0])]


def is_a_lost_sign(text: str) -> bool:
    return not PAGE_NUMBER.fullmatch(text) and LOST_SIGN.fullmatch(text) is not None


def has_a_sign(text: str) -> bool:
    return is_a_lost_sign(text) or SIGNED_AMOUNT.search(text) is not None

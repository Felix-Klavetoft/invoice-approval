lazy from decimal import Decimal

lazy from invoice_approval.sample_invoices.model import Line


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def in_groups_of_four(account: str) -> str:
    return " ".join(account[start : start + 4] for start in range(0, len(account), 4))


def split_over_pages(
    lines: tuple[Line, ...],
    first_page: int,
    later_pages: int,
) -> list[tuple[Line, ...]]:
    later = range(first_page, len(lines), later_pages)
    return [
        lines[:first_page],
        *(lines[start : start + later_pages] for start in later),
    ]

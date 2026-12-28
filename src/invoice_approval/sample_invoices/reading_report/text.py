from collections import Counter
from statistics import median
lazy from collections.abc import Collection, Iterable, Sequence
lazy from datetime import datetime

from invoice_approval.sample_invoices.reading_report.scores import Level, Verdict
lazy from invoice_approval.sample_invoices.reading_report.progress import Run
lazy from invoice_approval.sample_invoices.reading_report.scores import (
    CheckedInvoice,
    CheckedValue,
)

HELD_BACK = """**These are the held-back invoices.** \
Their layouts are not used to develop the reading or to set a limit.
"""
EVERY_LAYOUT = "every layout"
LEFT_TO_CHANCE = 0.05
ABOUT_THE_LEVELS = """The levels are the ones in `docs/matching.md`. \
`turned down` is what the model proposed for a value that the reader gives as missing.

No mistake in a few values does not mean that there are none. The last column has \
the largest real share of mistakes that would still show none in one run of twenty. \
It takes the values as independent of each other. Values in the same invoice are \
not, so for a level with many values from each invoice the real share can be larger.
"""
ABOUT_THE_DECISIONS = """Each invoice is checked and matched alone with its own \
order, by the rules in `docs/matching.md`. Nothing has been billed on the order \
before, and the supplier's account has not changed.
"""


def write_report(
    run: Run,
    started_at: datetime,
    ended_at: datetime,
    invoices: Sequence[CheckedInvoice],
    seconds: dict[str, float],
) -> str:
    wrong = [
        (invoice.file, _name(value.field), value.given, value.right)
        for invoice in invoices
        for value in invoice.values
        if value.verdict is Verdict.WRONG
    ]
    parts = [
        "# Reading report\n",
        *([HELD_BACK] if run.is_held_back else []),
        _table(
            ("What", "Value"),
            [
                ("Reader", run.reader),
                ("Command", f"`{run.command}`"),
                ("Commit", run.commit),
                ("Versions", run.versions),
                ("Computer", run.computer),
                ("Started", f"{started_at:%Y-%m-%d %H:%M} UTC"),
                ("Ended", f"{ended_at:%Y-%m-%d %H:%M} UTC"),
                ("Invoices", run.samples),
            ],
        ),
        "## Invoices\n",
        _table(
            (
                "Layout",
                "Invoices",
                "Every value right",
                "Something missing, nothing wrong",
                "Something wrong",
                "Not read",
            ),
            _count_invoices(invoices),
        ),
        "## Wrong values\n",
        _table(("File", "Field", "Given", "Right"), wrong),
        "## Confidence\n",
        ABOUT_THE_LEVELS,
        _table(
            ("Level", "Layout", "Values", "Right", "Wrong", "Real share of mistakes"),
            _count_levels(invoices),
        ),
        "### The levels of each field\n",
        _table(
            ("Field", "Level", "Values", "Right", "Wrong", "Real share of mistakes"),
            _count_levels_of_fields(invoices),
        ),
        "### What was turned down\n",
        _table(
            ("File", "Field", "Proposed", "Right"),
            [
                (invoice.file, _name(value.field), value.given, value.right)
                for invoice in invoices
                for value in invoice.values
                if value.level is Level.TURNED_DOWN
            ],
        ),
        "## Without a person\n",
        ABOUT_THE_DECISIONS,
        _table(
            (
                "Layout",
                "Invoices",
                "Would go through",
                "Of them with something wrong",
                "Real share of mistakes",
            ),
            _count_decisions(invoices),
        ),
        "### Why the others go to a person\n",
        _table(("Reason", "Invoices", "Only this reason"), _count_reasons(invoices)),
        "## Values\n",
        _table(
            (
                "Field",
                "Layout",
                "Values",
                *(verdict.capitalize() for verdict in Verdict),
                "Why missing",
            ),
            _count_values(invoices),
        ),
        "## Invoices that were not read\n",
        _table(
            ("File", "Layout", "Why"),
            [
                (invoice.file, invoice.layout, invoice.why_not_read.message)
                for invoice in invoices
                if invoice.why_not_read
            ],
        ),
        "## Time\n",
        _summarize(seconds.values()),
        _table(
            ("File", "Layout", "Line items", "Seconds", "Result"),
            [
                (
                    invoice.file,
                    invoice.layout,
                    str(invoice.line_count),
                    f"{seconds[invoice.file]:.1f}",
                    _describe(invoice),
                )
                for invoice in invoices
            ],
        ),
    ]
    return "\n".join(parts)


def _by_layout(
    invoices: Sequence[CheckedInvoice],
) -> list[tuple[str, list[CheckedInvoice]]]:
    layouts = sorted({invoice.layout for invoice in invoices})
    return [
        *(
            (layout, [each for each in invoices if each.layout == layout])
            for layout in layouts
        ),
        (EVERY_LAYOUT, list(invoices)),
    ]


def _count_invoices(invoices: Sequence[CheckedInvoice]) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    for layout, group in _by_layout(invoices):
        right = sum(invoice.is_all_right for invoice in group)
        not_read = sum(invoice.why_not_read is not None for invoice in group)
        wrong = sum(invoice.count(Verdict.WRONG) > 0 for invoice in group)
        counts = (right, len(group) - right - wrong - not_read, wrong, not_read)
        shares = (_share(count, len(group)) for count in counts)
        rows.append((layout, str(len(group)), *shares))
    return rows


def _count_levels(invoices: Sequence[CheckedInvoice]) -> list[tuple[str, ...]]:
    return [
        (level, layout, *_count_right(group, level))
        for level in Level
        for layout, group in _by_layout(invoices)
    ]


def _count_levels_of_fields(
    invoices: Sequence[CheckedInvoice],
) -> list[tuple[str, ...]]:
    fields = dict.fromkeys(
        value.field for invoice in invoices for value in invoice.values
    )
    return [
        (_name(field), level, *counts)
        for field in fields
        for level in Level
        for counts in [_count_right(invoices, level, field)]
        if counts[0] != "0"
    ]


def _count_right(
    invoices: Iterable[CheckedInvoice],
    level: Level,
    field: str | None = None,
) -> tuple[str, str, str, str]:
    values = [
        value.is_right
        for invoice in invoices
        for value in invoice.values
        if value.level is level and field in {None, value.field}
    ]
    count, right = len(values), sum(values)
    wrong = count - right
    if not count:
        return "0", "", "", ""
    return (
        str(count),
        _share(right, count),
        _share(wrong, count),
        _describe_real_share(wrong, count),
    )


def _count_decisions(invoices: Sequence[CheckedInvoice]) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    for layout, group in _by_layout(invoices):
        through = [invoice for invoice in group if not invoice.reasons]
        wrong = sum(not invoice.is_all_right for invoice in through)
        rows.append(
            (
                layout,
                str(len(group)),
                _share(len(through), len(group)),
                str(wrong),
                _describe_real_share(wrong, len(through)),
            ),
        )
    return rows


def _count_reasons(invoices: Sequence[CheckedInvoice]) -> list[tuple[str, ...]]:
    every = Counter(reason for invoice in invoices for reason in invoice.reasons)
    alone = Counter(
        invoice.reasons[0] for invoice in invoices if len(invoice.reasons) == 1
    )
    return [
        (f"`{reason}`", str(count), str(alone[reason]))
        for reason, count in every.most_common()
    ]


def _describe_real_share(wrong: int, count: int) -> str:
    if wrong or not count:
        return ""
    return f"up to {1 - LEFT_TO_CHANCE ** (1 / count):.1%}"


def _count_values(invoices: Sequence[CheckedInvoice]) -> list[tuple[str, ...]]:
    fields = dict.fromkeys(
        value.field for invoice in invoices for value in invoice.values
    )
    rows: list[tuple[str, ...]] = []
    for field in fields:
        for layout, group in _by_layout(invoices):
            values = [
                value
                for invoice in group
                for value in invoice.values
                if value.field == field
            ]
            verdicts = Counter(value.verdict for value in values)
            shares = [_share(verdicts[verdict], len(values)) for verdict in Verdict]
            rows.append(
                (_name(field), layout, str(len(values)), *shares, _reasons(values)),
            )
    return rows


def _reasons(values: Iterable[CheckedValue]) -> str:
    reasons = Counter(value.why_missing for value in values if value.why_missing)
    return ", ".join(f"{reason} {count}" for reason, count in reasons.most_common())


def _summarize(seconds: Collection[float]) -> str:
    return (
        f"The median is {median(seconds):.1f} seconds. "
        f"The longest is {max(seconds):.1f} seconds.\n"
    )


def _describe(invoice: CheckedInvoice) -> str:
    if invoice.why_not_read:
        return Verdict.NOT_READ
    counts = [
        f"{count} {verdict}"
        for verdict in (Verdict.WRONG, Verdict.MISSING)
        if (count := invoice.count(verdict))
    ] or ["every value right"]
    extra = ["an extra line"] if invoice.has_extra_lines else []
    return ", ".join([*counts, *extra])


def _name(field: str) -> str:
    return field.replace("_", " ")


def _share(count: int, whole: int) -> str:
    return f"{count} ({count / whole:.1%})"


def _table(headings: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        return "None.\n"
    lines = [headings, ["---"] * len(headings), *rows]
    return "".join(f"| {' | '.join(map(_escape, line))} |\n" for line in lines)


def _escape(cell: str) -> str:
    return " ".join(cell.split()).replace("|", "\\|")

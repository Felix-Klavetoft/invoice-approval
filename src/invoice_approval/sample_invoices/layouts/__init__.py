from collections.abc import Callable, Mapping
from types import MappingProxyType

from invoice_approval.sample_invoices.answers import InvoiceAnswers
from invoice_approval.sample_invoices.layouts import (
    classic,
    form,
    margin,
    modern,
    typewriter,
)
from invoice_approval.sample_invoices.model import Invoice
from invoice_approval.sample_invoices.sheet import Sheet

type Layout = Callable[[Sheet, Invoice], InvoiceAnswers]

DEVELOPMENT_LAYOUTS: Mapping[str, Layout] = MappingProxyType(
    {
        "classic": classic.draw,
        "modern": modern.draw,
        "typewriter": typewriter.draw,
    },
)
HELD_BACK_LAYOUTS: Mapping[str, Layout] = MappingProxyType(
    {
        "margin": margin.draw,
        "form": form.draw,
    },
)

from dataclasses import asdict, dataclass
from decimal import Decimal
from uuid import NAMESPACE_OID, UUID, uuid5
lazy from collections.abc import Mapping, Sequence

from invoice_approval.approval import NOTHING_READ
from invoice_approval.reading.reader import InvoiceReading, WhyNotRead
from invoice_approval.rules import (
    KnownSupplier,
    NotRead,
    Order,
    OrderLine,
    Reason,
    SavedRecords,
    choose_supplier,
    match,
)
from invoice_approval.sources import find_unsure, take_from
lazy from invoice_approval.reading.document_check import DocumentCheck
lazy from invoice_approval.sample_invoices.model import PurchaseOrder, Supplier


@dataclass(frozen=True)
class Register:
    suppliers: Mapping[str, KnownSupplier]
    orders: Mapping[str, Order]

    @classmethod
    def of(
        cls,
        suppliers: Sequence[Supplier],
        orders: Sequence[PurchaseOrder],
    ) -> Register:
        return cls(
            {
                each.name: KnownSupplier(
                    _id_of(each.number),
                    1,
                    each.name,
                    each.bank_account,
                    is_named=True,
                    street=each.street,
                    town=each.town,
                    email=each.email,
                )
                for each in suppliers
            },
            {
                each.number: Order(
                    id=_id_of(each.number),
                    version=1,
                    supplier_id=_id_of(each.supplier_number),
                    currency=each.currency,
                    responsible=None,
                    lines=tuple(
                        OrderLine(
                            UUID(int=number),
                            line.description,
                            line.unit_price,
                            Decimal(line.quantity),
                        )
                        for number, line in enumerate(each.lines)
                    ),
                )
                for each in orders
            },
        )

    def decide(
        self,
        result: InvoiceReading | WhyNotRead,
        check: DocumentCheck,
        other_texts: tuple[str, ...] | None,
    ) -> tuple[Reason, ...]:
        values = NOTHING_READ.model_copy(
            update=asdict(check) | {"other_texts": other_texts},
        )
        unsure: tuple[Reason, ...] = ()
        if isinstance(result, WhyNotRead):
            values = values.model_copy(update={"not_read": NotRead.READER_CANNOT_READ})
        else:
            taken = take_from(result)
            values = values.model_copy(update=dict(taken.values))
            unsure = find_unsure(taken.values, taken.sources)
        order = self.orders.get(values.order_number or "")
        named = self.suppliers.get(values.supplier or "")
        saved = SavedRecords(
            order,
            choose_supplier(order, [named] if named else []),
            several_have_the_name=False,
            same_number_exists=False,
            same_number_rejected=False,
            account_changed=False,
            unsure_values=unsure,
        )
        return match(values, saved).reasons


def _id_of(number: str) -> UUID:
    return uuid5(NAMESPACE_OID, number)

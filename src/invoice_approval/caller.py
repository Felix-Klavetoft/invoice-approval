from enum import StrEnum
from typing import NamedTuple
lazy from uuid import UUID


class Right(StrEnum):
    HAND_IN_EMAILS = "Emails.HandIn"
    READ_OWN_INVOICES = "Invoices.Read"
    READ_ALL_INVOICES = "Invoices.ReadAll"
    APPROVE_INVOICES = "Invoices.Approve"
    LOAD_ORDERS = "Orders.Load"


RIGHTS_OF_THE_DELIVERY_KEY = frozenset({Right.HAND_IN_EMAILS})
RIGHTS_A_PERSON_CAN_HAVE = frozenset(Right) - RIGHTS_OF_THE_DELIVERY_KEY


class Caller(NamedTuple):
    name: str
    rights: frozenset[Right]
    user_id: UUID | None


DELIVERY = Caller("delivery key", RIGHTS_OF_THE_DELIVERY_KEY, user_id=None)


def person(user_id: UUID, roles: frozenset[str]) -> Caller:
    rights = frozenset(right for right in RIGHTS_A_PERSON_CAN_HAVE if right in roles)
    return Caller(f"user {user_id}", rights, user_id)

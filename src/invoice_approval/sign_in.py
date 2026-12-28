import logging
from hashlib import sha256
from hmac import compare_digest
from typing import NamedTuple
lazy from collections.abc import Callable, Mapping
lazy from uuid import UUID

import jwt
from pydantic import BaseModel, ValidationError
lazy from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
lazy from starlette.datastructures import Headers

from invoice_approval.caller import DELIVERY, Caller, person

DELIVERY_KEY = "DELIVERY_KEY"
DELIVERY_KEY_HEADER = "X-Delivery-Key"
SHORTEST_DELIVERY_KEY = 32
ALGORITHMS = ["RS256"]
SCOPE = "access_as_user"
CLOCK_DIFFERENCE_SECONDS = 60

logger = logging.getLogger(__name__)


class SettingError(Exception):
    pass


class NotSignedInError(Exception):
    pass


class NoKeysError(Exception):
    pass


class WrongTenantError(jwt.InvalidTokenError):
    pass


class Claims(BaseModel):
    tid: UUID
    oid: UUID
    scp: str = ""
    roles: frozenset[str] = frozenset()


class TokenCheck(NamedTuple):
    issuer: str
    receiver: str
    tenant: UUID
    key_for: Callable[[str], RSAPublicKey]

    def read(self, token: str) -> Claims:
        claims = Claims.model_validate(
            jwt.decode(
                token,
                self.key_for(token),
                algorithms=ALGORITHMS,
                issuer=self.issuer,
                audience=self.receiver,
                leeway=CLOCK_DIFFERENCE_SECONDS,
                options={
                    "require": ["iss", "aud", "exp", "nbf", "iat"],
                    "strict_aud": True,
                    "enforce_minimum_key_length": True,
                },
            ),
        )
        if claims.tid != self.tenant:
            raise WrongTenantError
        return claims


class SignIn:
    def __init__(self, token_check: TokenCheck, delivery_key: str) -> None:
        self.token_check = token_check
        self.delivery_key_hash = sha256(delivery_key.encode()).digest()

    def caller(self, headers: Headers) -> Caller:
        keys = headers.getlist(DELIVERY_KEY_HEADER)
        authorizations = headers.getlist("Authorization")
        match keys, authorizations:
            case [key], []:
                return self.caller_with_key(key)
            case [], [authorization]:
                return self.caller_with_token(authorization)
            case _:
                raise NotSignedInError

    def caller_with_key(self, key: str) -> Caller:
        if compare_digest(sha256(key.encode()).digest(), self.delivery_key_hash):
            return DELIVERY
        logger.warning("Refused a wrong delivery key")
        raise NotSignedInError

    def caller_with_token(self, authorization: str) -> Caller:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer":
            raise NotSignedInError
        try:
            claims = self.token_check.read(token)
        except (jwt.PyJWTError, ValidationError) as error:
            logger.warning("Refused a token: %s", type(error).__name__)
            raise NotSignedInError from None
        roles = claims.roles if SCOPE in claims.scp.split() else frozenset[str]()
        return person(claims.oid, roles)


def read_setting(settings: Mapping[str, str], name: str) -> str:
    if value := settings.get(name, "").strip():
        return value
    message = f"The setting {name} is missing."
    raise SettingError(message)


def read_delivery_key(settings: Mapping[str, str]) -> str:
    key = read_setting(settings, DELIVERY_KEY)
    if len(key) < SHORTEST_DELIVERY_KEY:
        message = (
            f"The setting {DELIVERY_KEY} is shorter than {SHORTEST_DELIVERY_KEY}"
            " characters."
        )
        raise SettingError(message)
    if not (key.isascii() and key.isprintable()):
        message = (
            f"The setting {DELIVERY_KEY} has characters that are not printable ASCII."
        )
        raise SettingError(message)
    return key

import logging
import time
from math import inf
from threading import Lock
from typing import NamedTuple
from uuid import UUID
lazy from collections.abc import Mapping

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from invoice_approval.sign_in import (
    NoKeysError,
    SettingError,
    TokenCheck,
    read_setting,
)

MICROSOFT = "https://login.microsoftonline.com"
TENANT_ID = "ENTRA_TENANT_ID"
APP_ID = "ENTRA_APP_ID"
ANSWER_SECONDS = 5
SECONDS_SAVED = 300
SECONDS_BETWEEN_READS = 30
SECONDS_AFTER_A_FAULT = 5
SHORTEST_KEY_BITS = 2048

logger = logging.getLogger(__name__)


class LastRead(NamedTuple):
    keys: Mapping[str, RSAPublicKey]
    saved_until: float
    next_read: float
    failed: bool


class MicrosoftKeys:
    def __init__(self, address: str) -> None:
        self.client = jwt.PyJWKClient(
            address,
            cache_jwk_set=False,
            timeout=ANSWER_SECONDS,
        )
        self.last = LastRead({}, saved_until=-inf, next_read=-inf, failed=False)
        self.reading = Lock()

    def key_for(self, token: str) -> RSAPublicKey:
        key_id = jwt.get_unverified_header(token).get("kid", "")
        now = time.monotonic()
        last = self.last
        is_saved = now < last.saved_until
        if is_saved and key_id in last.keys:
            return last.keys[key_id]
        if now >= last.next_read:
            last = self.read_again(wait_seconds=0 if is_saved else ANSWER_SECONDS)
        if last.failed:
            raise NoKeysError
        if key := last.keys.get(key_id):
            return key
        raise jwt.InvalidKeyError

    def read_again(self, wait_seconds: float) -> LastRead:
        if not self.reading.acquire(timeout=wait_seconds):
            raise NoKeysError
        try:
            if time.monotonic() >= self.last.next_read:
                self.last = self.read()
            return self.last
        finally:
            self.reading.release()

    def read(self) -> LastRead:
        try:
            keys = usable_keys(self.client)
        except Exception:
            logger.exception("Microsoft's keys cannot be read")
            next_read = time.monotonic() + SECONDS_AFTER_A_FAULT
            return self.last._replace(next_read=next_read, failed=True)
        now = time.monotonic()
        return LastRead(
            keys,
            saved_until=now + SECONDS_SAVED,
            next_read=now + SECONDS_BETWEEN_READS,
            failed=False,
        )


def usable_keys(client: jwt.PyJWKClient) -> dict[str, RSAPublicKey]:
    keys = {
        key.key_id: key.key
        for key in client.get_signing_keys()
        if isinstance(key.key_id, str)
        and isinstance(key.key, RSAPublicKey)
        and key.key.key_size >= SHORTEST_KEY_BITS
    }
    if keys:
        return keys
    message = "The answer has no RSA key for signatures that is long enough."
    raise jwt.PyJWKSetError(message)


def live_token_check(
    settings: Mapping[str, str],
    keys_from: str = MICROSOFT,
) -> TokenCheck:
    tenant = read_id(settings, TENANT_ID)
    receiver = read_id(settings, APP_ID)
    keys = MicrosoftKeys(f"{keys_from}/{tenant}/discovery/v2.0/keys")
    issuer = f"{MICROSOFT}/{tenant}/v2.0"
    return TokenCheck(issuer, str(receiver), tenant, keys.key_for)


def read_id(settings: Mapping[str, str], name: str) -> UUID:
    try:
        return UUID(read_setting(settings, name))
    except ValueError:
        message = f"The setting {name} is not an id such as {UUID(int=0)}."
        raise SettingError(message) from None

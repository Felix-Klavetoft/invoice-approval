import sys
from argparse import ArgumentParser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from uuid import UUID
lazy from collections.abc import Sequence

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from invoice_approval.caller import Right
from invoice_approval.local_mode import ISSUER, RECEIVER, TENANT
from invoice_approval.sign_in import ALGORITHMS, SCOPE

LIFETIME = timedelta(hours=1)


class KeyFileError(Exception):
    pass


class LocalUser(NamedTuple):
    user_id: UUID
    rights: tuple[Right, ...]


USERS = {
    "vera": LocalUser(
        UUID("0c0e5e1f-0000-4000-8000-00000000000a"),
        (Right.READ_ALL_INVOICES, Right.APPROVE_INVOICES, Right.LOAD_ORDERS),
    ),
    "omar": LocalUser(
        UUID("0c0e5e1f-0000-4000-8000-00000000000b"),
        (Right.READ_OWN_INVOICES, Right.APPROVE_INVOICES),
    ),
}


def main(arguments: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="python -m invoice_approval.local_issuer",
        description="Print a token that signs in a test user to the core service in"
        " local mode for one hour.",
    )
    parser.add_argument("user", choices=USERS)
    parser.add_argument("--key", type=Path, default=Path("test-issuer/private.pem"))
    options = parser.parse_args(arguments)
    if not options.key.is_file():
        parser.error(f"{options.key} is not a file")
    try:
        token = sign(claims_of(USERS[options.user]), options.key)
    except KeyFileError as error:
        parser.error(str(error))
    sys.stdout.write(f"{token}\n")


def claims_of(user: LocalUser) -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "iss": ISSUER,
        "aud": RECEIVER,
        "tid": str(TENANT),
        "oid": str(user.user_id),
        "scp": SCOPE,
        "roles": list(user.rights),
        "iat": now,
        "nbf": now,
        "exp": now + LIFETIME,
    }


def sign(claims: dict[str, object], key: Path) -> str:
    [algorithm] = ALGORITHMS
    return jwt.encode(claims, read_private_key(key), algorithm)


def read_private_key(path: Path) -> RSAPrivateKey:
    try:
        key = load_pem_private_key(path.read_bytes(), password=None)
    except OSError as error:
        raise KeyFileError(str(error)) from error
    except ValueError, TypeError:
        key = None
    if isinstance(key, RSAPrivateKey):
        return key
    message = f"{path} does not hold an RSA private key without a password"
    raise KeyFileError(message)


if __name__ == "__main__":
    main()

from pathlib import Path
from uuid import UUID
lazy from collections.abc import Mapping

from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from invoice_approval.sign_in import SettingError, TokenCheck, read_setting

PUBLIC_KEY_FILE = "TEST_ISSUER_PUBLIC_KEY_FILE"
ISSUER = "https://test-issuer.example/v2.0"
RECEIVER = "0c0e5e1f-0000-4000-8000-000000000001"
TENANT = UUID("0c0e5e1f-0000-4000-8000-000000000002")


def local_token_check(settings: Mapping[str, str]) -> TokenCheck:
    key = read_public_key(Path(read_setting(settings, PUBLIC_KEY_FILE)))

    def key_for(_token: str) -> RSAPublicKey:
        return key

    return TokenCheck(ISSUER, RECEIVER, TENANT, key_for)


def read_public_key(path: Path) -> RSAPublicKey:
    try:
        key = load_pem_public_key(path.read_bytes())
    except OSError, ValueError:
        key = None
    if isinstance(key, RSAPublicKey):
        return key
    message = f"{PUBLIC_KEY_FILE} does not name a file with an RSA public key."
    raise SettingError(message)

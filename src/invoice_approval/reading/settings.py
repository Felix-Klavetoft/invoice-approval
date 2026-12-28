from contextlib import suppress
from ipaddress import ip_address
from typing import ClassVar, Self
lazy from collections.abc import Mapping

import httpx2
from pydantic import (
    BaseModel,
    ConfigDict,
    SecretStr,
    ValidationError,
    field_validator,
)

MAX_PORT = 65535


class SettingsError(Exception):
    pass


def is_this_computer(host: str) -> bool:
    if host == "localhost":
        return True
    with suppress(ValueError):
        return ip_address(host).is_loopback
    return False


class ServiceSettings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    names: ClassVar[Mapping[str, str]]
    example: ClassVar[str]

    url: str
    key: SecretStr

    @field_validator("url")
    @classmethod
    def is_plain_address(cls, url: str) -> str:
        message = f"must be an address such as {cls.example}"
        try:
            parts = httpx2.URL(url)
        except httpx2.InvalidURL:
            raise ValueError(message) from None
        is_web_address = parts.scheme in {"http", "https"} and parts.host
        is_possible = is_web_address and (parts.port or 0) <= MAX_PORT
        if not is_possible or parts.userinfo or parts.query or parts.fragment:
            raise ValueError(message)
        if parts.scheme != "https" and not is_this_computer(parts.host):
            message = "must start with https, unless it is on this computer"
            raise ValueError(message)
        return url.rstrip("/")

    @field_validator("key")
    @classmethod
    def fits_in_a_header(cls, key: SecretStr) -> SecretStr:
        text = key.get_secret_value()
        if not text or not text.isascii() or not text.isprintable() or " " in text:
            message = "must be one word of plain letters, digits and signs"
            raise ValueError(message)
        return key

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self:
        given = {
            field: environment[name]
            for field, name in cls.names.items()
            if environment.get(name)
        }
        try:
            return cls.model_validate(given)
        except ValidationError as error:
            problems = [
                f"{cls.names[str(problem['loc'][0])]}: {problem['msg']}"
                for problem in error.errors(include_input=False)
            ]
        raise SettingsError("; ".join(problems))

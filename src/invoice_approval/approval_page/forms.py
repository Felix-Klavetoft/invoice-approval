from typing import NamedTuple, Self
from urllib.parse import parse_qs

MOST_FIELDS = 5000
MOST_DIGITS = 9


class FormError(Exception):
    pass


class Form(NamedTuple):
    fields: dict[str, list[str]]

    @classmethod
    def read(cls, body: bytes) -> Self:
        try:
            return cls(
                parse_qs(
                    body.decode("ascii"),
                    keep_blank_values=True,
                    errors="strict",
                    max_num_fields=MOST_FIELDS,
                ),
            )
        except ValueError:
            raise FormError from None

    def all(self, name: str) -> list[str]:
        return self.fields.get(name, [])

    def one(self, name: str) -> str:
        match self.all(name):
            case [value]:
                return value
            case _:
                raise FormError

    def whole_number(self, name: str) -> int:
        return whole_number(self.one(name))


def whole_number(text: str) -> int:
    if text.isascii() and text.isdigit() and len(text) <= MOST_DIGITS:
        return int(text)
    raise FormError

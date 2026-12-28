from pathlib import PureWindowsPath
from typing import NamedTuple
lazy from argparse import ArgumentParser
lazy from collections.abc import Mapping

from invoice_approval.reading.foundry_reader import FoundryReader
from invoice_approval.reading.foundry_service import (
    ANALYZER,
    API_VERSION,
    FoundryService,
    FoundrySettings,
)
from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.local_reader import LocalReader
lazy from invoice_approval.reading.reader import Reader


class ConnectedReader(NamedTuple):
    reader: Reader
    about: str
    model: str


def add_reader_option(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--reader",
        choices=("local", "foundry"),
        default="local",
        help="local asks the model behind your gateway. foundry sends the PDF to "
        "Azure Content Understanding, which costs money (default: local)",
    )


def connect(name: str, environment: Mapping[str, str]) -> ConnectedReader:
    if name == "foundry":
        foundry = FoundrySettings.from_environment(environment)
        where = "a service on this computer, not Azure" if foundry.is_here else "Azure"
        return ConnectedReader(
            FoundryReader(FoundryService(foundry)),
            f"foundry, with {ANALYZER} and API version {API_VERSION} at {where}",
            ANALYZER,
        )
    gateway = GatewaySettings.from_environment(environment)
    return ConnectedReader(
        LocalReader(Gateway(gateway)),
        f"local, which asks the gateway for {PureWindowsPath(gateway.model).name}",
        gateway.model,
    )

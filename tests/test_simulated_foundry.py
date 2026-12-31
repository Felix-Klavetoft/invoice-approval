import json
from importlib import import_module
from itertools import chain
from typing import Any
from unittest.mock import Mock
lazy from collections.abc import Iterator
lazy from pathlib import Path

import pytest
from fastapi.testclient import TestClient
lazy from fastapi import FastAPI
lazy from httpx2 import Response

from invoice_approval.sample_invoices.__main__ import main as write_samples
from invoice_approval.sample_invoices.special_cases import main as write_special_cases
from simulated_foundry.__main__ import main
from simulated_foundry.contents import read_folder
from simulated_foundry.mistakes import Mistake, MistakeKind
from simulated_foundry.service import Behavior, make_service

COUNT = 12
FILE = "0002.pdf"
KEY = {"Ocp-Apim-Subscription-Key": "simulated-key"}
ANALYZE = "/contentunderstanding/analyzers/prebuilt-invoice:analyzeBinary"
RESULTS = "/contentunderstanding/analyzerResults"
VERSION = "?api-version=2025-11-01"
A4_HEIGHT_IN_POINTS = 841.89

DEFAULT = Behavior()

type Json = dict[str, Any]

pdfium: Any = import_module("pypdfium2")


@pytest.fixture(scope="module", name="folder")
def sample_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("samples")
    write_samples([str(folder), "--count", str(COUNT), "--seed", "1"])
    return folder


def start(folder: Path, behavior: Behavior, *mistakes: Mistake) -> TestClient:
    service = make_service(read_folder(folder, mistakes), behavior)
    return TestClient(service, headers=KEY)


def send(client: TestClient, folder: Path, file: str = FILE) -> Response:
    pdf = (folder / "invoices" / file).read_bytes()
    return client.post(f"{ANALYZE}{VERSION}", content=pdf)


def poll_to_the_end(client: TestClient, sent: Response) -> list[Json]:
    location = sent.headers["Operation-Location"]
    answers: list[Json] = [client.get(location).json()]
    while answers[-1]["status"] == "Running":
        answers.append(client.get(location).json())
    return answers


def read(folder: Path, *mistakes: Mistake, file: str = FILE) -> Json:
    client = start(folder, DEFAULT, *mistakes)
    answer = poll_to_the_end(client, send(client, folder, file))[-1]
    [content] = answer["result"]["contents"]
    return content


def leaves(fields: Json, before: str = "") -> Iterator[tuple[str, Json]]:
    for name, field in fields.items():
        path = f"{before}{name}"
        match field:
            case {"valueObject": parts}:
                yield from leaves(parts, f"{path}.")
            case {"valueArray": [*entries]}:
                numbered: Json = {str(at): each for at, each in enumerate(entries)}
                yield from leaves(numbered, f"{path}.")
            case _:
                yield path, field


def value_key(field: Json) -> str:
    return f"value{field['type'].capitalize()}"


def text_at(content: Json, field: Json) -> str:
    [span] = field["spans"]
    return content["markdown"][span["offset"] : span["offset"] + span["length"]]


def corners(source: str) -> tuple[int, list[tuple[float, float]]]:
    page, *numbers = source.removeprefix("D(").removesuffix(")").split(",")
    points = [float(number) * 72 for number in numbers]
    return int(page), list(zip(points[::2], points[1::2], strict=True))


def test_a_sent_invoice_is_accepted_and_its_result_is_ready_later(folder: Path) -> None:
    client = start(folder, Behavior(running_polls=2))

    sent = send(client, folder)
    answers = poll_to_the_end(client, sent)

    operation = sent.json()["id"]
    assert sent.status_code == 202
    assert sent.json()["status"] == "Running"
    assert sent.headers["Operation-Location"] == (
        f"http://testserver{RESULTS}/{operation}{VERSION}"
    )
    assert [each["status"] for each in answers] == ["Running", "Running", "Succeeded"]
    assert [each["id"] for each in answers] == [operation] * 3
    assert answers[0]["result"]["contents"] == []
    result = answers[-1]["result"]
    assert result["analyzerId"] == "prebuilt-invoice"
    assert result["apiVersion"] == "2025-11-01"


def test_the_fields_have_the_known_correct_answers(folder: Path) -> None:
    for number in range(1, COUNT + 1):
        known = json.loads(
            (folder / "answers" / f"{number:04}.json").read_text(encoding="utf-8"),
        )["invoice"]
        found = {
            path: field.get(value_key(field))
            for path, field in leaves(read(folder, file=f"{number:04}.pdf")["fields"])
        }

        lines = chain.from_iterable(
            {
                f"LineItems.{position}.ProductCode": line["item"]["value"],
                f"LineItems.{position}.Description": line["description"]["value"],
                f"LineItems.{position}.Quantity": line["quantity"]["value"],
                f"LineItems.{position}.UnitPrice.Amount": float(
                    line["unit_price"]["value"],
                ),
                f"LineItems.{position}.TotalAmount.Amount": float(
                    line["amount"]["value"],
                ),
            }.items()
            for position, line in enumerate(known["lines"])
        )
        assert {
            path: each
            for path, each in found.items()
            if not path.endswith(".CurrencyCode")
        } == {
            "VendorName": known["supplier"]["value"],
            "InvoiceId": known["invoice_number"]["value"],
            "PONumber": known["order_number"]["value"],
            "InvoiceDate": known["date"]["value"],
            "SubtotalAmount.Amount": float(known["subtotal"]["value"]),
            "TaxDetails.0.Amount.Amount": float(known["tax"]["value"]),
            "TaxDetails.0.NetAmount.Amount": float(known["subtotal"]["value"]),
            "TotalTaxAmount.Amount": float(known["tax"]["value"]),
            "TotalAmount.Amount": float(known["total"]["value"]),
            "VendorTaxId": None,
            **dict(lines),
        }
        assert {
            each for path, each in found.items() if path.endswith(".CurrencyCode")
        } == {known["currency"]["value"]}


def test_each_source_and_span_is_the_same_text_in_the_pdf(folder: Path) -> None:
    pages_seen: set[int] = set()
    for number in range(1, COUNT + 1):
        file = f"{number:04}.pdf"
        content = read(folder, file=file)
        texts = [
            page.get_textpage()
            for page in pdfium.PdfDocument(folder / "invoices" / file)
        ]
        assert content["endPageNumber"] == len(texts) == len(content["pages"])
        printed = [
            (field["source"], field["spans"][0])
            for _, field in leaves(content["fields"])
            if "source" in field
        ]
        printed += [
            (line["source"], line["span"])
            for page in content["pages"]
            for line in page["lines"]
        ]
        for page in content["pages"]:
            tops = [corners(line["source"])[1][0][1] for line in page["lines"]]
            assert tops == sorted(tops)
        for source, span in printed:
            page, [upper_left, upper_right, lower_right, lower_left] = corners(source)
            assert upper_left[1] == upper_right[1] < lower_left[1] == lower_right[1]
            assert upper_left[0] == lower_left[0] < upper_right[0] == lower_right[0]
            text = texts[page - 1].get_text_bounded(
                lower_left[0] - 0.01,
                A4_HEIGHT_IN_POINTS - lower_left[1] - 0.01,
                upper_right[0] + 0.01,
                A4_HEIGHT_IN_POINTS - upper_right[1] + 0.01,
            )
            end = span["offset"] + span["length"]
            assert text.strip() == content["markdown"][span["offset"] : end]
            pages_seen.add(page)
    assert pages_seen == {1, 2}


def test_worked_out_values_have_neither_source_nor_confidence(folder: Path) -> None:
    fields = dict(leaves(read(folder)["fields"]))

    worked_out = {
        path
        for path, field in fields.items()
        if field.keys() == {"type", value_key(field)}
    }
    assert worked_out == {
        path
        for path in fields
        if path.endswith(".CurrencyCode")
        or path in {"SubtotalAmount.Amount", "TotalTaxAmount.Amount"}
    }
    assert fields["VendorTaxId"].keys() == {"type", "confidence"}


def test_the_bank_account_is_on_the_page_and_in_no_field(folder: Path) -> None:
    content = read(folder)

    assert "ZZ00" in content["markdown"]
    assert "ZZ00" not in str(content["fields"])


@pytest.mark.parametrize(
    ("kind", "path", "changed"),
    [
        (MistakeKind.MISSING_VALUE, "InvoiceId", {"valueString", "spans", "source"}),
        (MistakeKind.MISSING_VALUE, "TotalAmount.CurrencyCode", {"valueString"}),
        (MistakeKind.MISSING_SOURCE, "PONumber", {"spans", "source"}),
        (MistakeKind.MISSING_CONFIDENCE, "TotalAmount.Amount", {"confidence"}),
        (MistakeKind.WRONG_VALUE, "VendorName", {"valueString"}),
        (MistakeKind.WRONG_VALUE, "InvoiceDate", {"valueDate"}),
        (MistakeKind.WRONG_VALUE, "LineItems.0.Quantity", {"valueNumber"}),
        (MistakeKind.WRONG_VALUE, "TotalAmount.Amount", {"valueNumber"}),
        (MistakeKind.WRONG_VALUE, "TotalAmount.CurrencyCode", {"valueString"}),
        (MistakeKind.WRONG_PLACE, "InvoiceId", {"spans", "source"}),
        (MistakeKind.WRONG_PLACE, "VendorName", {"spans", "source"}),
        (MistakeKind.WRONG_PLACE, "LineItems.0.UnitPrice.Amount", {"spans", "source"}),
        (
            MistakeKind.WRONG_PLACE,
            "LineItems.0.TotalAmount.Amount",
            {"spans", "source"},
        ),
    ],
)
def test_a_planted_mistake_changes_only_its_part_of_its_field(
    folder: Path,
    kind: MistakeKind,
    path: str,
    changed: set[str],
) -> None:
    right = read(folder)
    planted = read(folder, Mistake(FILE, path, kind))
    other_file = read(folder, Mistake("0001.pdf", "VendorName", kind))

    right_fields = dict(leaves(right.pop("fields")))
    planted_fields = dict(leaves(planted.pop("fields")))
    assert planted == right
    assert dict(leaves(other_file["fields"])) == right_fields
    was, became = right_fields.pop(path), planted_fields.pop(path)
    assert planted_fields == right_fields
    assert {key for key in was if was[key] != became.get(key)} == changed
    assert became.keys() == (
        was.keys() - changed if kind.startswith("missing") else was.keys()
    )
    if kind == MistakeKind.WRONG_PLACE:
        assert became["spans"] in [each.get("spans") for each in right_fields.values()]
        assert text_at(right, became) != text_at(right, was)


def test_the_same_call_gives_the_same_answer(folder: Path) -> None:
    mistakes = [Mistake("all", "InvoiceId", MistakeKind.WRONG_VALUE)]

    assert read(folder, *mistakes) == read(folder, *mistakes)


PDF = b"%PDF-1.4 another file"
OTHER_KEY = {"Ocp-Apim-Subscription-Key": "another"}


@pytest.mark.parametrize(
    ("call", "status", "codes"),
    [
        (("POST", ANALYZE + VERSION, b""), 400, ["InvalidRequest", "ContentEmpty"]),
        (
            ("POST", ANALYZE + VERSION, b"JVBERi0xLjQ="),
            400,
            ["InvalidRequest", "FailedToExtractPageCount"],
        ),
        (("POST", ANALYZE + VERSION, PDF), 400, ["InvalidRequest", "NotSimulated"]),
        (("POST", ANALYZE, PDF), 400, ["MissingApiVersionParameter"]),
        (
            ("POST", f"{ANALYZE}?api-version=2024-12-01-preview", PDF),
            400,
            ["UnsupportedApiVersionValue"],
        ),
        (
            ("POST", ANALYZE.replace("invoice", "receipt") + VERSION, PDF),
            404,
            ["NotFound", "ModelNotFound"],
        ),
        (
            ("POST", ANALYZE.removesuffix("Binary") + VERSION, b"{}"),
            404,
            ["NotFound", "NotSimulated"],
        ),
        (
            ("DELETE", f"{RESULTS}/1{VERSION}", b""),
            404,
            ["NotFound", "NotSimulated"],
        ),
        (("POST", f"{ANALYZE}/{VERSION}", PDF), 404, ["NotFound", "NotSimulated"]),
        (("GET", f"{RESULTS}/1/{VERSION}", b""), 404, ["NotFound", "NotSimulated"]),
        (("GET", f"{RESULTS}/1", b""), 400, ["MissingApiVersionParameter"]),
        (
            ("GET", f"{RESULTS}/1{VERSION}", b""),
            404,
            ["NotFound", "OperationNotFound"],
        ),
    ],
)
def test_a_wrong_call_is_refused(
    folder: Path,
    call: tuple[str, str, bytes],
    status: int,
    codes: list[str],
) -> None:
    method, url, body = call

    response = start(folder, DEFAULT).request(method, url, content=body)

    error = response.json()["error"]
    inner = [error["innererror"]["code"]] if "innererror" in error else []
    assert response.status_code == status
    assert [error["code"], *inner] == codes
    assert response.headers["x-ms-error-code"] == codes[0]


@pytest.mark.parametrize(
    ("option", "status"),
    [
        ("stringEncoding=codePoint", 202),
        ("stringEncoding=utf16", 400),
        ("range=1", 400),
        ("processingLocation=global", 400),
    ],
)
def test_an_option_that_is_not_simulated_is_refused(
    folder: Path,
    option: str,
    status: int,
) -> None:
    pdf = (folder / "invoices" / FILE).read_bytes()

    response = start(folder, DEFAULT).post(f"{ANALYZE}{VERSION}&{option}", content=pdf)

    assert response.status_code == status


@pytest.mark.parametrize("key", [{}, OTHER_KEY], ids=["no key", "another key"])
def test_a_call_without_the_right_key_is_refused(
    folder: Path,
    key: dict[str, str],
) -> None:
    client = start(folder, DEFAULT)
    location = send(client, folder).headers["Operation-Location"]
    del client.headers["Ocp-Apim-Subscription-Key"]
    client.headers.update(key)

    refused = [send(client, folder), client.get(location)]

    assert [each.status_code for each in refused] == [401, 401]
    assert [each.json()["error"]["code"] for each in refused] == ["401", "401"]


def test_a_file_over_the_limit_is_refused(folder: Path) -> None:
    response = start(folder, DEFAULT).post(
        f"{ANALYZE}{VERSION}",
        content=b"%PDF-",
        headers={"Content-Length": "200000001"},
    )

    assert response.status_code == 413


def test_the_first_calls_of_each_kind_can_be_too_many(folder: Path) -> None:
    client = start(folder, Behavior(too_many_requests=1, running_polls=0))

    refused = send(client, folder)
    sent = send(client, folder)
    results = [client.get(sent.headers["Operation-Location"]) for _ in range(2)]

    assert [refused.status_code, sent.status_code] == [429, 202]
    assert [each.status_code for each in results] == [429, 200]
    assert refused.headers["Retry-After"] == results[0].headers["Retry-After"] == "1"
    assert results[1].json()["status"] == "Succeeded"


def test_an_analysis_can_fail(folder: Path) -> None:
    client = start(folder, Behavior(fails=True))

    answers = poll_to_the_end(client, send(client, folder))

    assert [each["status"] for each in answers] == ["Running", "Failed"]
    assert answers[-1]["error"]["code"] == "InternalServerError"
    assert "result" not in answers[-1]


def test_the_command_answers_only_on_this_computer_and_says_what_it_is(
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    started: list[tuple[TestClient, str, int]] = []

    def run(service: FastAPI, *, host: str, port: int) -> None:
        started.append((TestClient(service, headers=KEY), host, port))

    monkeypatch.setattr("uvicorn.run", run)

    main([str(folder), "--port", "8123"])

    [(client, host, port)] = started
    answers = poll_to_the_end(client, send(client, folder))
    assert (host, port) == ("127.0.0.1", 8123)
    assert [each["status"] for each in answers] == ["Running", "Succeeded"]
    assert "say nothing about how well Foundry reads" in capsys.readouterr().out


@pytest.mark.parametrize(
    "mistake",
    [
        ("9999.pdf", "InvoiceId", "wrong-value"),
        ("all", "BankAccount", "wrong-value"),
        ("all", "InvoiceId", "wrong"),
        ("all", "TotalTaxAmount.Amount", "missing-source"),
        ("all", "TotalTaxAmount.Amount", "wrong-place"),
        ("all", "VendorTaxId", "missing-value"),
    ],
)
def test_a_mistake_that_cannot_be_planted_stops_the_start(
    folder: Path,
    mistake: tuple[str, str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([str(folder), "--mistake", *mistake])

    assert stopped.value.code == 2
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("all", "wrong-value"), (FILE, "wrong-value")),
        (("all", "wrong-value"), (FILE, "missing-value")),
        ((FILE, "missing-value"), ("all", "wrong-value")),
        ((FILE, "missing-source"), (FILE, "missing-value")),
    ],
)
def test_two_mistakes_in_the_same_part_of_a_field_stop_the_start(
    folder: Path,
    first: tuple[str, str],
    second: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("uvicorn.run", Mock())
    planted = [
        ("--mistake", file, "InvoiceId", kind) for file, kind in (first, second)
    ]

    with pytest.raises(SystemExit) as stopped:
        main([str(folder), *chain.from_iterable(planted)])

    assert stopped.value.code == 2
    assert (
        f"InvoiceId in {FILE} has two mistakes that change the same part of it: "
        f"{first[1]} and {second[1]}"
    ) in capsys.readouterr().err


def test_a_folder_without_values_to_answer_with_stops_the_start(tmp_path: Path) -> None:
    write_special_cases([str(tmp_path / "special")])

    for folder in ("special", "missing"):
        with pytest.raises(SystemExit) as stopped:
            main([str(tmp_path / folder)])
        assert stopped.value.code == 2


def test_a_port_that_does_not_exist_is_named(
    folder: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([str(folder), "--port", "99999"])

    assert stopped.value.code == 2
    assert "99999 is not a port from 1 to 65535" in capsys.readouterr().err

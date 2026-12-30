import json
import logging
from decimal import Decimal
from io import BytesIO
from socket import create_server
from typing import Any
lazy from collections.abc import Sequence
lazy from pathlib import Path

import pytest
from pydantic import SecretStr, TypeAdapter
from reportlab.pdfgen.canvas import Canvas

from invoice_approval.reading import foundry_reader
from invoice_approval.reading.__main__ import main
from invoice_approval.reading.foundry_reader import FoundryReader
from invoice_approval.reading.foundry_service import FoundryService, FoundrySettings
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.reader import (
    Companies,
    Found,
    InvoiceReading,
    Missing,
    NextStep,
    NotReadError,
    Value,
    WhyMissing,
    WhyNotRead,
)
from invoice_approval.reading.settings import SettingsError
from invoice_approval.sample_invoices.__main__ import main as write_samples
from invoice_approval.sample_invoices.answers import InvoiceAnswers, SampleAnswers
from invoice_approval.sample_invoices.model import BUYER
from simulated_foundry.contents import digest, read_folder
from simulated_foundry.mistakes import Mistake, MistakeKind
from simulated_foundry.service import KEY, Behavior, make_service
from tests.foundry_stand_in import (
    RESULT,
    FoundryStandIn,
    Reply,
    accepted,
    operation,
    refusal,
    serve,
    write_certificate,
)
lazy from invoice_approval.reading.page import Segment

ANSWERS = TypeAdapter(SampleAnswers)
AT_ONCE = Behavior(running_polls=0)
FILE = "0002.pdf"
HEADER = (
    "supplier",
    "invoice_number",
    "order_number",
    "date",
    "currency",
    "tax",
    "total",
)
CELLS = ("description", "quantity", "unit_price", "amount")
SUMS = {"currency", "tax", "total"}
POINTS_PER_INCH = 72
PAGE_HEIGHT_IN_INCHES = 11


@pytest.fixture(scope="module", name="samples")
def sample_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("samples")
    write_samples([str(folder), "--count", "6", "--seed", "1"])
    return folder


def companies_in(samples: Path) -> Companies:
    suppliers = json.loads((samples / "suppliers.json").read_bytes())
    return Companies((BUYER.name,), tuple(each["name"] for each in suppliers))


def shown_in(samples: Path, file: str) -> InvoiceAnswers:
    path = samples / "answers" / file.replace(".pdf", ".json")
    return ANSWERS.validate_json(path.read_bytes()).invoice


def connect(url: str, seconds: float = 30) -> FoundryReader:
    settings = FoundrySettings(url=url, key=SecretStr(KEY), seconds=seconds)
    return FoundryReader(FoundryService(settings))


def read(
    samples: Path,
    *mistakes: Mistake,
    behavior: Behavior = AT_ONCE,
) -> InvoiceReading:
    with serve(make_service(read_folder(samples, mistakes), behavior)) as url:
        pdf = (samples / "invoices" / FILE).read_bytes()
        return connect(url).read(pdf, companies_in(samples))


def values_in(reading: InvoiceReading) -> dict[str, Value[Any]]:
    lines = {
        f"{position}.{cell}": getattr(line, cell)
        for position, line in enumerate(reading.lines)
        for cell in CELLS
    }
    return {name: getattr(reading, name) for name in HEADER} | lines


def right_values(shown: InvoiceAnswers) -> dict[str, object]:
    lines = {
        f"{position}.{cell}": getattr(line, cell).value
        for position, line in enumerate(shown.lines)
        for cell in CELLS
    }
    return {name: getattr(shown, name).value for name in HEADER} | lines


def found_in(reading: InvoiceReading) -> dict[str, object]:
    return {
        name: value.value
        for name, value in values_in(reading).items()
        if isinstance(value, Found)
    }


def levels_in(reading: InvoiceReading) -> dict[str, str]:
    return {
        name: value.confidence
        for name, value in values_in(reading).items()
        if isinstance(value, Found)
    }


def test_each_value_of_the_sample_invoices_is_found_at_its_place(samples: Path) -> None:
    with serve(make_service(read_folder(samples, []), AT_ONCE)) as url:
        for number in range(1, 7):
            file = f"{number:04}.pdf"
            shown = shown_in(samples, file)
            pdf = (samples / "invoices" / file).read_bytes()

            reading = connect(url).read(pdf, companies_in(samples))

            assert found_in(reading) == right_values(shown)
            for name in set(HEADER) - {"currency"}:
                [source] = getattr(reading, name).sources
                place = getattr(shown, name).place
                assert source.place.page == place.page
                middle = (source.place.bottom + source.place.top) / 2
                assert place.bottom < middle < place.top


EACH_KIND_BUT_NO_CONFIDENCE = [
    MistakeKind.MISSING_VALUE,
    MistakeKind.MISSING_SOURCE,
    MistakeKind.WRONG_VALUE,
    MistakeKind.WRONG_PLACE,
]
WORKED_OUT = [MistakeKind.MISSING_VALUE, MistakeKind.WRONG_VALUE]


@pytest.mark.parametrize(
    ("field", "kind", "missing"),
    [
        (field, kind, missing)
        for field, kinds, missing in [
            ("VendorName", EACH_KIND_BUT_NO_CONFIDENCE, {"supplier"}),
            ("InvoiceId", EACH_KIND_BUT_NO_CONFIDENCE, {"invoice_number"}),
            ("PONumber", EACH_KIND_BUT_NO_CONFIDENCE, {"order_number"}),
            ("InvoiceDate", EACH_KIND_BUT_NO_CONFIDENCE, {"date"}),
            ("TotalAmount.Amount", EACH_KIND_BUT_NO_CONFIDENCE, SUMS),
            ("TaxDetails.0.Amount.Amount", EACH_KIND_BUT_NO_CONFIDENCE, SUMS),
            ("TotalTaxAmount.Amount", WORKED_OUT, SUMS),
            ("TotalAmount.CurrencyCode", WORKED_OUT, {"currency"}),
            (
                "LineItems.0.UnitPrice.CurrencyCode",
                [MistakeKind.WRONG_VALUE],
                {"currency"},
            ),
            (
                "LineItems.0.Description",
                EACH_KIND_BUT_NO_CONFIDENCE,
                {"0.description"},
            ),
            ("LineItems.0.Quantity", EACH_KIND_BUT_NO_CONFIDENCE, {"0.quantity"}),
            (
                "LineItems.0.UnitPrice.Amount",
                EACH_KIND_BUT_NO_CONFIDENCE,
                {"0.unit_price"},
            ),
            (
                "LineItems.0.TotalAmount.Amount",
                EACH_KIND_BUT_NO_CONFIDENCE,
                {"0.amount"},
            ),
        ]
        for kind in kinds
    ],
)
def test_a_mistake_leaves_its_value_missing_and_the_others_right(
    samples: Path,
    field: str,
    kind: MistakeKind,
    missing: set[str],
) -> None:
    right = right_values(shown_in(samples, FILE))

    reading = read(samples, Mistake(FILE, field, kind))

    assert found_in(reading) == {
        name: value for name, value in right.items() if name not in missing
    }


def test_one_right_cell_at_its_place_is_enough_to_find_the_row(samples: Path) -> None:
    right = right_values(shown_in(samples, FILE))
    left_out = {
        "0.description": "LineItems.0.Description",
        "0.unit_price": "LineItems.0.UnitPrice.Amount",
        "0.amount": "LineItems.0.TotalAmount.Amount",
    }

    reading = read(
        samples,
        *(Mistake(FILE, each, MistakeKind.MISSING_VALUE) for each in left_out.values()),
    )

    assert values_in(reading).keys() == right.keys()
    assert found_in(reading) == {
        name: value for name, value in right.items() if name not in left_out
    }


def test_a_value_that_foundry_left_out_says_so(samples: Path) -> None:
    left_out = Mistake(FILE, "InvoiceId", MistakeKind.MISSING_VALUE)
    without_place = Mistake(FILE, "PONumber", MistakeKind.MISSING_SOURCE)

    reading = read(samples, left_out, without_place)

    assert reading.invoice_number == Missing(WhyMissing.NOT_ANSWERED)
    assert reading.order_number == Missing(WhyMissing.NO_SOURCE)


def test_a_low_number_from_the_service_lowers_the_level_and_keeps_the_value(
    samples: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usual = read(samples)
    without_number = Mistake(FILE, "InvoiceId", MistakeKind.MISSING_CONFIDENCE)
    monkeypatch.setattr(foundry_reader, "LEAST_CONFIDENCE", 1)

    lowered = read(samples, without_number)

    assert found_in(lowered) == found_in(usual)
    before, after = levels_in(usual), levels_in(lowered)
    no_number = {"invoice_number", "currency", "tax"}
    assert {name for name in before if before[name] == after[name]} == no_number
    assert {before[name] for name in ("supplier", "0.amount")} == {"high"}
    assert {after[name] for name in ("supplier", "0.amount")} == {"medium"}
    assert (before["date"], after["date"]) == ("medium", "low")


def boxes_around(segment: Segment, texts: Sequence[str], height: float) -> str:
    boxes: list[str] = []
    start = 0
    for text in texts:
        start = segment.text.index(text, start)
        place = segment.source(start, start + len(text)).place
        left, right = place.left / POINTS_PER_INCH, place.right / POINTS_PER_INCH
        top, bottom = (
            height - points / POINTS_PER_INCH for points in (place.top, place.bottom)
        )
        corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
        numbers = ",".join(f"{x:.4f},{y:.4f}" for x, y in corners)
        boxes.append(f"D({place.page},{numbers})")
        start += len(text)
    return ";".join(boxes)


@pytest.mark.parametrize(
    "texts",
    [
        ["Extension cable, 3 m"],
        ["Extension cable,", "3 m"],
        ["Extension", "cable,", "3", "m"],
    ],
)
def test_a_low_number_counts_however_the_service_splits_the_place(
    samples: Path,
    texts: list[str],
) -> None:
    pdf = (samples / "invoices" / FILE).read_bytes()
    [segment] = [
        segment
        for segment in lay_out(read_letters(pdf)).segments
        if segment.text == "Extension cable, 3 m"
    ]
    contents = read_folder(samples, ())
    content: dict[str, Any] = contents[digest(pdf)]
    [field] = [
        item["valueObject"]["Description"]
        for item in content["fields"]["LineItems"]["valueArray"]
        if item["valueObject"]["Description"]["valueString"] == segment.text
    ]
    usual = levels_in(read(samples))
    source = boxes_around(segment, texts, content["pages"][0]["height"])
    field |= {"source": source, "confidence": 0.2}

    with serve(make_service(contents, AT_ONCE)) as url:
        reading = connect(url).read(pdf, companies_in(samples))

    changed = levels_in(reading).items() - usual.items()
    assert changed == {("1.description", "low")}


def test_a_slow_and_busy_service_is_waited_for(samples: Path) -> None:
    slow_and_busy = Behavior(running_polls=1, too_many_requests=1)

    reading = read(samples, behavior=slow_and_busy)

    assert found_in(reading) == right_values(shown_in(samples, FILE))


def test_a_failed_analysis_gives_no_reading(samples: Path) -> None:
    with pytest.raises(NotReadError) as stopped:
        read(samples, behavior=Behavior(running_polls=0, fails=True))

    assert stopped.value.why is WhyNotRead.FOUNDRY_FAILED
    assert stopped.value.why.next_step is NextStep.TRY_AGAIN


type Text = tuple[float, float, str]

PAGE: list[Text] = [
    (50, 680, "Description"),
    (250, 680, "Quantity"),
    (330, 680, "Unit price"),
    (430, 680, "Total"),
    (50, 660, "Packing tape"),
    (250, 660, "3"),
    (330, 660, "100.00"),
    (430, 660, "300.00"),
    (330, 592, "VAT 20% on 200.00"),
    (450, 592, "40.00"),
    (330, 580, "VAT 5% on 100.00"),
    (450, 580, "5.00"),
    (330, 568, "Total"),
    (450, 568, "GBP 345.00"),
]


def draw(texts: Sequence[Text]) -> bytes:
    file = BytesIO()
    canvas: Any = Canvas(
        file,
        pagesize=(612, PAGE_HEIGHT_IN_INCHES * POINTS_PER_INCH),
        invariant=1,
    )
    canvas.setFont("Helvetica", 10)
    for left, bottom, text in texts:
        canvas.drawString(left, bottom, text)
    canvas.save()
    return file.getvalue()


def amount(pdf: bytes, text: str, number: float) -> dict[str, Any]:
    [place] = [
        segment.source().place
        for segment in lay_out(read_letters(pdf)).segments
        if segment.text == text
    ]
    across = place.left / POINTS_PER_INCH, place.right / POINTS_PER_INCH
    down = [
        PAGE_HEIGHT_IN_INCHES - points / POINTS_PER_INCH
        for points in (place.top, place.bottom)
    ]
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    numbers = ",".join(f"{across[x]:.4f},{down[y]:.4f}" for x, y in corners)
    return {
        "type": "object",
        "valueObject": {
            "Amount": {
                "type": "number",
                "valueNumber": number,
                "source": f"D(1,{numbers})",
            },
            "CurrencyCode": {"type": "string", "valueString": "GBP"},
        },
    }


@pytest.mark.parametrize(
    ("listed", "whole", "is_found"),
    [
        (["40.00", "5.00"], 45, True),
        ([], 45, True),
        (["40.00"], 45, False),
        (["40.00", "5.00"], 40, False),
        (["40.00", "5.00", "5.00"], 45, False),
    ],
)
def test_the_page_proves_a_tax_that_foundry_worked_out(
    listed: list[str],
    whole: float,
    *,
    is_found: bool,
) -> None:
    pdf = draw(PAGE)
    fields: dict[str, Any] = {
        "TotalAmount": amount(pdf, "GBP 345.00", 345),
        "TotalTaxAmount": {"valueObject": {"Amount": {"valueNumber": whole}}},
        "TaxDetails": {
            "valueArray": [
                {"valueObject": {"Amount": amount(pdf, text, float(text))}}
                for text in listed
            ],
        },
    }
    page = {"pageNumber": 1, "height": PAGE_HEIGHT_IN_INCHES}
    content = {"unit": "inch", "pages": [page], "fields": fields}
    done = operation("Succeeded", result={"contents": [content]})

    with serve(FoundryStandIn([accepted(), done])) as url:
        reading = connect(url).read(pdf, Companies((BUYER.name,), ()))

    if is_found:
        assert isinstance(reading.tax, Found)
        assert reading.tax.value == Decimal(45)
        assert [each.text for each in reading.tax.sources] == ["40.00", "5.00"]
        assert found_in(reading) == {"currency": "GBP", "tax": 45, "total": 345}
    else:
        assert found_in(reading) == {}


def test_an_empty_text_counts_as_left_out() -> None:
    page = {"pageNumber": 1, "height": PAGE_HEIGHT_IN_INCHES}
    fields = {"InvoiceId": {"type": "string", "valueString": ""}}
    content = {"unit": "inch", "pages": [page], "fields": fields}
    done = operation("Succeeded", result={"contents": [content]})

    with serve(FoundryStandIn([accepted(), done])) as url:
        reading = connect(url).read(draw(PAGE), Companies((BUYER.name,), ()))

    assert reading.invoice_number == Missing(WhyMissing.NOT_ANSWERED)


NO_CONTENT = operation("Succeeded", result={"contents": []})
INVOICE = draw([(50, 700, "Invoice")])


def why_not_read(
    stand_in: FoundryStandIn,
    pdf: bytes = INVOICE,
    seconds: float = 30,
) -> NotReadError:
    with serve(stand_in) as url, pytest.raises(NotReadError) as stopped:
        connect(url, seconds).read(pdf, Companies((BUYER.name,), ()))
    return stopped.value


@pytest.mark.parametrize(
    ("replies", "why"),
    [
        ([refusal(401, "401")], WhyNotRead.FOUNDRY_KEY_REFUSED),
        ([refusal(403, "Forbidden")], WhyNotRead.FOUNDRY_KEY_REFUSED),
        (
            [refusal(404, "NotFound", "ModelNotFound")],
            WhyNotRead.FOUNDRY_REQUEST_REFUSED,
        ),
        (
            [refusal(400, "InvalidRequest", "FailedToExtractPageCount")],
            WhyNotRead.FOUNDRY_REFUSED_FILE,
        ),
        ([Reply(413, "too large")], WhyNotRead.FOUNDRY_REFUSED_FILE),
        ([refusal(503, "ServiceUnavailable")], WhyNotRead.FOUNDRY_FAILED),
        ([Reply(404, "<html>Hello</html>")], WhyNotRead.FOUNDRY_ANSWER_UNKNOWN),
        ([Reply(200, "<html>Hello</html>")], WhyNotRead.FOUNDRY_ANSWER_UNKNOWN),
        (
            [Reply(307, "", {"Location": "/elsewhere"})],
            WhyNotRead.FOUNDRY_ANSWER_UNKNOWN,
        ),
        ([Reply(202, {})], WhyNotRead.FOUNDRY_ANSWER_UNKNOWN),
        ([accepted(), Reply(200, "{}")], WhyNotRead.FOUNDRY_ANSWER_UNKNOWN),
        (
            [accepted(), refusal(404, "NotFound", "OperationNotFound")],
            WhyNotRead.FOUNDRY_FAILED,
        ),
        ([accepted(), operation("Canceled")], WhyNotRead.FOUNDRY_FAILED),
        (
            [
                accepted(),
                operation(
                    "Failed",
                    error={
                        "code": "InvalidRequest",
                        "innererror": {"code": "ContentEmpty"},
                    },
                ),
            ],
            WhyNotRead.FOUNDRY_REFUSED_FILE,
        ),
        ([accepted(), NO_CONTENT], WhyNotRead.FOUNDRY_ANSWER_NOT_IN_FORMAT),
        (
            [accepted(), operation("Succeeded")],
            WhyNotRead.FOUNDRY_ANSWER_NOT_IN_FORMAT,
        ),
    ],
)
def test_a_fault_is_named_and_the_key_stays_out_of_it(
    replies: list[Reply],
    why: WhyNotRead,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    stand_in = FoundryStandIn(replies)

    error = why_not_read(stand_in)

    assert error.why is why
    assert len(stand_in.calls) == len(replies)
    assert KEY not in str(error)
    assert KEY not in caplog.text


@pytest.mark.parametrize(
    "location",
    [
        "{there}" + RESULT,
        "http://127.0.0.1:1" + RESULT,
        "https://foundry.example" + RESULT,
        "{here}@foundry.example" + RESULT,
        "//foundry.example" + RESULT,
        RESULT,
    ],
)
def test_the_key_goes_to_no_other_address(location: str) -> None:
    elsewhere = FoundryStandIn([NO_CONTENT])
    with serve(elsewhere) as there:
        stand_in = FoundryStandIn([accepted(location.replace("{there}", there))])

        error = why_not_read(stand_in)

    assert error.why is WhyNotRead.FOUNDRY_ANSWER_UNKNOWN
    assert [call.method for call in stand_in.calls] == ["POST"]
    assert elsewhere.calls == []


def test_the_calls_are_the_documented_ones() -> None:
    stand_in = FoundryStandIn([accepted(), NO_CONTENT])

    why_not_read(stand_in)

    [sent, asked] = stand_in.calls
    assert (sent.method, sent.path) == (
        "POST",
        "/contentunderstanding/analyzers/prebuilt-invoice:analyzeBinary",
    )
    assert sent.headers["content-type"] == "application/pdf"
    assert int(sent.headers["content-length"]) == len(INVOICE)
    assert (asked.method, asked.path) == ("GET", RESULT)
    for call in stand_in.calls:
        assert call.headers["ocp-apim-subscription-key"] == KEY


def test_a_wait_is_as_long_as_the_service_asks() -> None:
    running = operation("Running")._replace(headers={"Retry-After": "2"})
    stand_in = FoundryStandIn([accepted(), running, NO_CONTENT])

    why_not_read(stand_in)

    [_, first, second] = stand_in.calls
    assert second.at - first.at >= 2


@pytest.mark.parametrize(
    ("retry_after", "seconds"),
    [("60", 30), ("Wed, 01 Jan 2121 00:00:00 GMT", 30), ("1", 1)],
)
def test_a_wait_past_the_time_limit_is_not_begun(
    retry_after: str,
    seconds: float,
) -> None:
    headers = {"Retry-After": retry_after}
    busy = FoundryStandIn([Reply(429, "", headers)])
    slow = FoundryStandIn([accepted(), operation("Running")._replace(headers=headers)])

    assert why_not_read(busy, seconds=seconds).why is WhyNotRead.FOUNDRY_BUSY
    assert why_not_read(slow, seconds=seconds).why is WhyNotRead.FOUNDRY_SLOW
    assert len(busy.calls) == 1
    assert len(slow.calls) == 2


def test_a_service_that_never_answers_is_given_up() -> None:
    with create_server(("127.0.0.1", 0)) as silent:
        reader = connect(f"http://127.0.0.1:{silent.getsockname()[1]}", seconds=1)
        with pytest.raises(NotReadError) as stopped:
            reader.read(INVOICE, Companies((BUYER.name,), ()))

    assert stopped.value.why is WhyNotRead.FOUNDRY_SLOW


def test_a_service_that_is_down_is_named() -> None:
    with serve(FoundryStandIn([])) as url:
        pass

    with pytest.raises(NotReadError) as stopped:
        connect(url).read(INVOICE, Companies((BUYER.name,), ()))

    assert stopped.value.why is WhyNotRead.FOUNDRY_DOWN


def test_a_certificate_that_is_not_trusted_is_a_matter_of_settings(
    tmp_path: Path,
) -> None:
    with (
        serve(FoundryStandIn([]), write_certificate(tmp_path)) as url,
        pytest.raises(NotReadError) as stopped,
    ):
        connect(url).read(INVOICE, Companies((BUYER.name,), ()))

    assert stopped.value.why.next_step is NextStep.CORRECT_SETTINGS


def test_a_file_without_text_is_not_sent() -> None:
    stand_in = FoundryStandIn([accepted(), NO_CONTENT])

    error = why_not_read(stand_in, draw([]))

    assert error.why is WhyNotRead.NO_TEXT
    assert stand_in.calls == []


@pytest.mark.parametrize(
    ("endpoint", "is_accepted"),
    [
        ("https://made-up.services.ai.azure.com/", True),
        ("http://127.0.0.1:8020", True),
        ("http://localhost:8020", True),
        ("http://[::1]:8020", True),
        ("http://made-up.services.ai.azure.com", False),
        ("http://localhost.example", False),
        ("http://192.168.1.4:8020", False),
        ("https://me:hunter2@made-up.services.ai.azure.com", False),
        ("made-up.services.ai.azure.com", False),
    ],
)
def test_the_endpoint_is_encrypted_or_on_this_computer(
    endpoint: str,
    *,
    is_accepted: bool,
) -> None:
    environment = {"READING_FOUNDRY_ENDPOINT": endpoint, "READING_FOUNDRY_KEY": KEY}

    if is_accepted:
        settings = FoundrySettings.from_environment(environment)
        assert settings.url == endpoint.rstrip("/")
        assert KEY not in repr(settings)
    else:
        with pytest.raises(SettingsError, match="READING_FOUNDRY_ENDPOINT") as stopped:
            FoundrySettings.from_environment(environment)
        assert KEY not in str(stopped.value)
        assert "hunter2" not in str(stopped.value)
        assert "http://127.0.0.1:8080" not in str(stopped.value)


def test_the_command_reads_with_foundry_only_when_asked(
    samples: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    command = [
        str(samples / "invoices" / FILE),
        "--suppliers",
        str(samples / "suppliers.json"),
        "--own-name",
        BUYER.name,
    ]
    monkeypatch.delenv("READING_GATEWAY_URL", raising=False)
    monkeypatch.setenv("READING_FOUNDRY_KEY", KEY)

    with serve(make_service(read_folder(samples, []), AT_ONCE)) as url:
        monkeypatch.setenv("READING_FOUNDRY_ENDPOINT", url)
        main([*command, "--reader", "foundry"])
        written = json.loads(capsys.readouterr().out)
        with pytest.raises(SystemExit) as stopped:
            main(command)

    total = shown_in(samples, FILE).total.value
    assert written["total"]["value"] == str(total)
    assert written["total"]["confidence"] == "high"
    assert written["currency"]["confidence"] == "medium"
    assert stopped.value.code == 2
    assert "READING_GATEWAY_URL" in capsys.readouterr().err

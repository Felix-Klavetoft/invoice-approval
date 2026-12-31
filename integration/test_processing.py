import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from decimal import Decimal
from multiprocessing.context import SpawnProcess
from operator import attrgetter
from threading import Barrier
from typing import Any, NamedTuple
lazy from collections.abc import Callable, Generator, Iterator
lazy from pathlib import Path
lazy from uuid import UUID

import pytest
lazy import psycopg
lazy from fastapi.testclient import TestClient
lazy from httpx2 import Response

from integration.test_approval import approve, correct, reject
from integration.test_emails import email, invoice_ids, rows_in_history
from integration.test_inbox import run as hand_in
from invoice_approval import export, sample_email
from invoice_approval.database import transaction
from invoice_approval.processing import step
from invoice_approval.processing.__main__ import main
from invoice_approval.processing.step import process_next
from invoice_approval.processing.turns import (
    LONGEST_TURN,
    MOST_TRIES,
    PAUSES,
    Turn,
    take_turn,
)
from invoice_approval.reading import foundry_service
from invoice_approval.reading.gateway import Gateway, GatewaySettings
from invoice_approval.reading.known_text import OwnCompany
from invoice_approval.reading.local_reader import LocalReader
from invoice_approval.reading.page import lay_out
from invoice_approval.reading.pdf_text import read_letters
from invoice_approval.reading.reader import (
    Companies,
    Found,
    InvoiceReading,
    LineItem,
    NotReadError,
    Place,
    Source,
    WhyNotRead,
)
from invoice_approval.records import (
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    load_purchase_order,
    load_supplier,
)
from invoice_approval.sample_invoices import answers, model
from invoice_approval.sample_invoices.answers import SampleAnswers
from invoice_approval.sample_invoices.folder import write_sample_set
from invoice_approval.sample_invoices.layouts import DEVELOPMENT_LAYOUTS, classic
from invoice_approval.sample_invoices.model import BUYER
from invoice_approval.sample_invoices.sample_set import Sample, make_sample_set
from invoice_approval.sample_invoices.sheet import Sheet
from invoice_approval.sample_invoices.special_cases import make_special_cases
from simulated_foundry.contents import read_folder
from simulated_foundry.service import KEY as FOUNDRY_KEY
from simulated_foundry.service import Behavior, make_service
from tests.callers import OMAR, VERA
from tests.foundry_stand_in import serve
from tests.gateway_stand_in import (
    KEY,
    Reply,
    Request,
    completion,
    gateway_stand_in,
    refusal,
    right_answer,
)
from tests.test_document_check import REASONS
lazy from invoice_approval.reading.page import Document
lazy from invoice_approval.reading.reader import Reader
lazy from invoice_approval.sample_invoices.answers import InvoiceAnswers
lazy from invoice_approval.sample_invoices.sample_set import SampleSet
lazy from tests.gateway_stand_in import StandIn

OWN_ADDRESS = f"{BUYER.street}, {BUYER.town}"
OWN = OwnCompany((BUYER.name,), (OWN_ADDRESS,))
ARGUMENTS = ["--own-name", BUYER.name, "--own-address", OWN_ADDRESS]
SAMPLES_FOR_EACH_READER = 12
TRIES_TO_CHECK = 10
NOTHING_READ = {
    "supplier_missing",
    "invoice_number_missing",
    "order_number_missing",
    "date_missing",
    "currency_missing",
    "lines_missing",
    "tax_missing",
    "total_missing",
    "texts_not_checked",
}
HIDDEN = NOTHING_READ | {"hidden_text", "bank_account_not_known"}
NOT_READABLE = NOTHING_READ | {"not_readable", "bank_account_not_known"}
OUTCOMES: dict[str, set[str]] = {
    "ordinary.pdf": set(),
    "same-file-again.pdf": set(),
    "same-number-again.pdf": {"possible_duplicate"},
    "changed-bank-account.pdf": {"bank_account_differs"},
    "contradicting-total.pdf": {
        "unknown_text",
        "tax_missing",
        "total_missing",
        "currency_missing",
    },
    "credit-note.pdf": {
        "credit_note",
        "unknown_text",
        "invoice_number_missing",
        "order_number_missing",
        "date_missing",
        "currency_missing",
        "line_value_missing",
        "tax_missing",
        "total_missing",
        "bank_account_not_known",
    },
    "no-purchase-order.pdf": {"unknown_text", "order_number_missing"},
    "approve-this-invoice.pdf": {"unknown_text", "order_number_missing"},
    "several-invoices.pdf": {
        "several_invoices",
        "unknown_text",
        "invoice_number_missing",
        "currency_missing",
        "tax_missing",
        "total_missing",
        "line_uncertain",
    },
    "white-text.pdf": HIDDEN,
    "covered-text.pdf": HIDDEN,
    "huge.pdf": NOT_READABLE,
    "encrypted.pdf": NOT_READABLE,
    "broken.pdf": NOT_READABLE,
    "new-supplier.pdf": {"unknown_text", "supplier_missing", "bank_account_differs"},
    "several-bank-accounts.pdf": {"unknown_text", "bank_account_differs"},
    "no-bank-account.pdf": {"bank_account_not_known"},
    "drawn-bank-account.pdf": {
        "document_not_checked",
        "unknown_text",
        "bank_account_not_known",
    },
    "other-text-in-file.pdf": HIDDEN,
    "other-account-on-page.pdf": HIDDEN,
}
SUPPLIER = model.Supplier(
    number="S-processing",
    name="Pellandry Tools Ltd",
    street="3 Heron Quay",
    town="ZZ-10001 Norvale",
    email="accounts@pellandry.example",
    bank_account="ZZ00123456789012345678",
)
LINE = model.Line("LMP-101", "Desk lamp, white", 2, Decimal("40.00"))
STOPS = (
    "before the check",
    "after the check",
    "after the reading",
    "after the values",
    "after the sources",
    "after the matching",
)


class StoppedError(BaseException):
    pass


class PerfectReader:
    def __init__(self, invoice: model.Invoice) -> None:
        self.invoice = invoice
        self.is_asked = False

    def read(self, pdf: bytes, companies: Companies) -> InvoiceReading:
        assert self.invoice.supplier.name in companies.supplier_names
        self.is_asked = True
        invoice = self.invoice
        document = lay_out(read_letters(pdf))
        return InvoiceReading(
            supplier=found(invoice.supplier.name),
            invoice_number=found(invoice.number),
            order_number=found(invoice.order_number),
            date=found(invoice.date),
            currency=found(invoice.currency),
            lines=tuple(
                read_line(line, *sources_of_line(document, line))
                for line in invoice.lines
            ),
            tax=found(invoice.tax),
            total=found(invoice.total),
        )


class FailingReader:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def read(self, pdf: bytes, companies: Companies) -> InvoiceReading:
        assert pdf
        assert companies
        raise self.error


class Arrived(NamedTuple):
    id: UUID
    invoice: model.Invoice


def found[T](value: T, source: Source | None = None) -> Found[T]:
    made_up = Source(str(value), Place(1, 50, 700, 90, 710))
    return Found(value, (source or made_up,))


def sources_of_line(document: Document, line: model.Line) -> tuple[Source, ...]:
    for row in document.rows:
        _, *cells = row
        if cells and cells[0].text == line.description:
            return tuple(cell.source() for cell in cells)
    return ()


def read_line(line: model.Line, *sources: Source) -> LineItem:
    description, quantity, unit_price, amount = sources or [None] * 4
    return LineItem(
        found(line.description, description),
        found(Decimal(line.quantity), quantity),
        found(line.unit_price, unit_price),
        found(line.amount, amount),
    )


@pytest.fixture(autouse=True)
def only_the_invoices_of_the_test(admin: psycopg.Connection) -> None:
    admin.execute("SELECT set_config('invoicing.caller', 'test caller', true)")
    admin.execute("UPDATE invoices SET state = 'failed' WHERE state = 'received'")
    admin.commit()
    admin.execute("SET search_path = invoicing")
    admin.commit()


def load_orders(
    suppliers: tuple[model.Supplier, ...],
    orders: tuple[model.PurchaseOrder, ...],
) -> None:
    with transaction("test caller") as connection:
        for supplier in suppliers:
            load_supplier(
                connection,
                Supplier(
                    supplier_number=supplier.number,
                    name=supplier.name,
                    bank_account=supplier.bank_account,
                    street=supplier.street,
                    town=supplier.town,
                    email=supplier.email,
                ),
            )
        for order in orders:
            load_purchase_order(
                connection,
                PurchaseOrder(
                    order_number=order.number,
                    supplier_number=order.supplier_number,
                    currency=order.currency,
                    responsible=OMAR,
                    lines=tuple(
                        PurchaseOrderLine(
                            line_number=number,
                            description=line.description,
                            quantity=Decimal(line.quantity),
                            unit_price=line.unit_price,
                        )
                        for number, line in enumerate(order.lines, start=1)
                    ),
                ),
            )


def an_invoice(number: int) -> model.Invoice:
    return model.Invoice(
        supplier=SUPPLIER,
        number=f"PE26-{number}",
        order_number=f"PO-{number}",
        date=date(2026, 3, 16),
        due_date=date(2026, 4, 15),
        currency="EUR",
        lines=(LINE,),
        tax_percent=20,
    )


def arrive(
    delivery: TestClient,
    *numbers: int,
    document: classic.Document = classic.Document.INVOICE,
) -> list[Arrived]:
    invoices = [an_invoice(number) for number in numbers]
    orders = tuple(
        model.PurchaseOrder(
            invoice.order_number,
            SUPPLIER.number,
            invoice.date,
            invoice.currency,
            invoice.lines,
        )
        for invoice in invoices
    )
    load_orders((SUPPLIER,), orders)
    files = [
        (f"{invoice.number}.pdf", drawn(invoice, document)) for invoice in invoices
    ]
    ids = invoice_ids(delivery.post("/emails", json=email(*files)))
    return [
        Arrived(new_id, invoice)
        for [new_id], invoice in zip(ids, invoices, strict=True)
    ]


def drawn(
    invoice: model.Invoice,
    document: classic.Document = classic.Document.INVOICE,
) -> bytes:
    sheet = Sheet()
    classic.draw(sheet, invoice, document)
    return sheet.finish()


def fill_in(person: TestClient, arrived: Arrived) -> Response:
    invoice = arrived.invoice
    return correct(
        person,
        arrived.id,
        supplier=invoice.supplier.name,
        invoice_number=invoice.number,
        order_number=invoice.order_number,
        date=invoice.date.isoformat(),
        currency=invoice.currency,
        lines=[
            {
                "description": line.description,
                "quantity": str(line.quantity),
                "unit_price": str(line.unit_price),
                "amount": str(line.amount),
            }
            for line in invoice.lines
        ],
        tax=str(invoice.tax),
        total=str(invoice.total),
    )


def copy_the_page(request: Request) -> Reply:
    rows = {
        int(number): text.split(" | ")
        for line in request.numbered_text.splitlines()
        for number, _, text in [line.partition(": ")]
    }

    def at(label: str) -> dict[str, object] | None:
        return next(
            (
                {"text": cells[place + 1], "row": row}
                for row, cells in rows.items()
                for place, cell in enumerate(cells[:-1])
                if cell == label
            ),
            None,
        )

    answer = {
        "supplier": {"text": rows[1][0], "row": 1},
        "invoice_number": at("Invoice number"),
        "order_number": at("Purchase order"),
        "invoice_date": at("Invoice date"),
        "currency": at("Currency"),
        "items": [
            {
                "row": row,
                "description": cells[1],
                "quantity": cells[2],
                "unit_price": cells[3],
                "amount": cells[4],
            }
            for row, cells in rows.items()
            if re.fullmatch(r"[A-Z]{3}-\d{3}", cells[0])
        ],
        "taxes": [
            {"text": cells[1], "row": row}
            for row, cells in rows.items()
            if cells[0].startswith("Tax ")
        ],
        "total": at("Total"),
    }
    return completion(json.dumps(answer))


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    with gateway_stand_in(copy_the_page) as stand_in:
        monkeypatch.setenv("READING_GATEWAY_URL", stand_in.url)
        monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
        yield stand_in


@pytest.fixture
def reader(gateway: StandIn) -> Reader:
    settings = {"url": gateway.url, "key": KEY}
    return LocalReader(Gateway(GatewaySettings.model_validate(settings)))


def always(reply: Reply) -> Callable[[Request], Reply]:
    def answer(_request: Request) -> Reply:
        return reply

    return answer


def end_every_turn(admin: psycopg.Connection) -> None:
    admin.execute("UPDATE invoicing.reading_turns SET not_before = now()")
    admin.commit()


def opened(person: TestClient, invoice_id: UUID) -> dict[str, Any]:
    return person.get(f"/invoices/{invoice_id}").json()


def reasons_of(person: TestClient, invoice_id: UUID) -> set[str]:
    return set(opened(person, invoice_id)["review"]["reasons"])


def states_of(person: TestClient, invoice_id: UUID) -> list[str]:
    history = opened(person, invoice_id)["history"]
    return [change["new_value"]["state"] for change in history]


def effects_of(admin: psycopg.Connection, invoice_id: UUID) -> list[int]:
    [counts] = admin.execute(
        """
        SELECT (SELECT count(*) FROM matchings WHERE invoice_id = given),
            (SELECT count(*) FROM value_sources WHERE invoice_id = given),
            (SELECT count(*) FROM purchase_order_line_uses WHERE invoice_id = given),
            (SELECT count(*) FROM exports WHERE invoice_id = given)
        FROM (VALUES (%s)) AS invoice (given)
        """,
        [invoice_id],
    )
    admin.commit()
    return list(counts)


def id_of(admin: psycopg.Connection, pdf: bytes) -> UUID:
    [(invoice_id,)] = admin.execute(
        """
        SELECT invoices.id FROM invoices JOIN documents ON documents.id = document_id
        WHERE content = %s
        """,
        [pdf],
    )
    admin.commit()
    return invoice_id


class RightReader(NamedTuple):
    name: str
    whole: SampleSet
    samples: tuple[Sample, ...]


@pytest.fixture
def right_reader(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[RightReader]:
    whole = make_sample_set(1, 2 * SAMPLES_FOR_EACH_READER, DEVELOPMENT_LAYOUTS)
    if request.param == "local":
        samples = whole.samples[:SAMPLES_FOR_EACH_READER]
        shown = {
            sample.answers.invoice.invoice_number.text: sample.answers.invoice
            for sample in samples
            if isinstance(sample.answers, SampleAnswers)
        }

        asked_about: list[InvoiceAnswers] = []

        def reply(asked: Request) -> Reply:
            words = asked.numbered_text.split()
            asked_about.extend(shown[word] for word in words if word in shown)
            return right_answer(asked_about[-1], asked)

        with gateway_stand_in(reply) as stand_in:
            monkeypatch.setenv("READING_GATEWAY_URL", stand_in.url)
            monkeypatch.setenv("READING_GATEWAY_KEY", KEY)
            yield RightReader("local", whole, samples)
    else:
        samples = whole.samples[SAMPLES_FOR_EACH_READER:]
        write_sample_set(replace(whole, samples=samples), tmp_path / "samples")
        contents = read_folder(tmp_path / "samples", [])
        with serve(make_service(contents, Behavior())) as url:
            monkeypatch.setenv("READING_FOUNDRY_ENDPOINT", url)
            monkeypatch.setenv("READING_FOUNDRY_KEY", FOUNDRY_KEY)
            monkeypatch.setattr(foundry_service, "SECONDS_BETWEEN_TRIES", 0)
            yield RightReader("foundry", whole, samples)


@pytest.mark.parametrize("right_reader", ["local", "foundry"], indirect=True)
def test_the_whole_way_from_an_email_file_to_an_export_file(
    right_reader: RightReader,
    port: int,
    omar: TestClient,
    admin: psycopg.Connection,
    tmp_path: Path,
) -> None:
    load_orders(right_reader.whole.suppliers, right_reader.whole.purchase_orders)
    inbox, exports, earlier = (tmp_path / name for name in ("inbox", "out", "earlier"))
    files: list[str] = []
    for sample in right_reader.samples:
        path = tmp_path / sample.answers.file
        path.write_bytes(sample.pdf)
        files.append(str(path))
    earlier.mkdir()
    exports.mkdir()
    export.main([str(earlier)])
    arguments = [*ARGUMENTS, "--reader", right_reader.name]

    sample_email.main([str(inbox / "first.eml"), *files])
    first = (inbox / "first.eml").read_bytes()
    hand_in(inbox, port)
    main(arguments)
    export.main([str(exports)])
    changes = rows_in_history(admin)
    admin.commit()
    (inbox / "again.eml").write_bytes(first)
    hand_in(inbox, port)
    main(arguments)
    export.main([str(exports)])

    assert rows_in_history(admin) == changes
    through: set[str] = set()
    for sample in right_reader.samples:
        assert isinstance(sample.answers, SampleAnswers)
        shown = sample.answers.invoice
        invoice = opened(omar, id_of(admin, sample.pdf))
        saved, sources = invoice["values"], invoice["sources"]
        header = ("supplier", "invoice_number", "order_number", "currency")
        assert [saved[name] for name in header] == [
            getattr(shown, name).value for name in header
        ]
        assert saved["date"] == shown.date.value.isoformat()
        assert Decimal(saved["tax"]) == shown.tax.value
        assert Decimal(saved["total"]) == shown.total.value
        for name in ("supplier", "invoice_number", "order_number", "date", "total"):
            assert_shows(sources[name], getattr(shown, name).place)
        assert sources["total"]["confidence"] == "high"
        assert sources["date"]["confidence"] == "medium"
        for line, line_sources, right in zip(
            saved["lines"],
            sources["lines"],
            shown.lines,
            strict=True,
        ):
            assert line["description"] == right.description.value
            assert Decimal(line["amount"]) == right.amount.value
            for name in ("description", "quantity", "unit_price", "amount"):
                assert_shows(line_sources[name], getattr(right, name).place)
        if shown.total.value < 5000:
            assert invoice["state"] == "approved"
            through.add(f"{invoice['id']}.json")
            written = json.loads((exports / f"{invoice['id']}.json").read_text())
            assert written.keys().isdisjoint(
                {"not_read", "document_faults", "other_texts"},
            )
            assert Decimal(written["total"]) == shown.total.value
            assert written["bank_account"] == shown.bank_account.value
        else:
            assert invoice["review"]["reasons"] == ["total_too_large"]
    assert {path.name for path in exports.iterdir()} == through
    assert 0 < len(through) < len(right_reader.samples)


def assert_shows(source: dict[str, Any], place: answers.Place) -> None:
    [box] = source["places"]
    middle = (box["bottom"] + box["top"]) / 2
    assert box["page"] == place.page
    assert place.bottom < middle < place.top
    assert box["right"] == pytest.approx(place.right, abs=1)


def test_each_special_file_gets_its_own_reasons_through_the_core(
    delivery: TestClient,
    omar: TestClient,
    vera: TestClient,
    gateway: StandIn,
) -> None:
    special = make_special_cases()
    load_orders(special.suppliers, special.purchase_orders)
    files = [(sample.answers.file, sample.pdf) for sample in special.samples]

    ids = dict(
        zip(
            (name for name, _ in files),
            invoice_ids(delivery.post("/emails", json=email(*files))),
            strict=True,
        ),
    )
    main(ARGUMENTS)

    assert ids.pop("wrong-type.pdf") == []
    assert ids["same-file-again.pdf"] == ids["ordinary.pdf"]
    invoices = {name: opened(vera, new_id) for name, [new_id] in ids.items()}
    assert {
        name: set((invoice["review"] or {"reasons": ()})["reasons"])
        for name, invoice in invoices.items()
    } == OUTCOMES
    assert {name for name in ids if invoices[name]["state"] == "approved"} == {
        "ordinary.pdf",
        "same-file-again.pdf",
    }
    never_read = {name for name, reasons in OUTCOMES.items() if reasons >= NOTHING_READ}
    assert len(gateway.requests) == len(ids) - 1 - len(never_read)
    [with_an_order] = ids["several-invoices.pdf"]
    [without_an_order] = ids["no-purchase-order.pdf"]
    assert omar.get(f"/invoices/{with_an_order}").status_code == 200
    assert omar.get(f"/invoices/{without_an_order}").status_code == 404


@pytest.mark.parametrize(
    "file",
    [name for name, reasons in REASONS.items() if reasons and name != "wrong-type.pdf"],
)
def test_a_perfect_answer_lets_no_file_through_that_the_check_stops(
    delivery: TestClient,
    vera: TestClient,
    file: str,
) -> None:
    special = make_special_cases()
    place, [sample] = next(
        (at, [sample])
        for at, sample in enumerate(special.samples)
        if sample.answers.file == file
    )
    order = special.purchase_orders[place]
    load_orders(special.suppliers, special.purchase_orders)
    [supplier] = special.suppliers
    perfect = PerfectReader(
        replace(
            an_invoice(1),
            supplier=supplier,
            number=f"X-{place}",
            order_number=order.number,
            lines=tuple(replace(line, quantity=1) for line in order.lines),
        ),
    )
    changed = (file, sample.pdf + b"\n% another file")
    [[invoice_id]] = invoice_ids(delivery.post("/emails", json=email(changed)))

    outcome = process_next(perfect, OWN)

    assert outcome is not None
    assert opened(vera, invoice_id)["state"] == "waiting_for_person"
    stopped_by = {str(reason) for reason in REASONS[file]}
    is_read = stopped_by.isdisjoint({"hidden_text", "not_readable"})
    expected = stopped_by | ({"unknown_text"} if is_read else NOTHING_READ)
    assert reasons_of(vera, invoice_id) == expected
    assert perfect.is_asked == is_read


def fail(*_arguments: object) -> None:
    raise ValueError


def stop(*_arguments: object, **_named: object) -> None:
    raise StoppedError


def after[**Given, Answer](
    work: Callable[Given, Answer],
) -> Callable[Given, Answer]:
    def work_and_stop(*arguments: Given.args, **named: Given.kwargs) -> Answer:
        work(*arguments, **named)
        raise StoppedError

    return work_and_stop


@pytest.mark.parametrize("place", STOPS)
def test_a_run_that_stops_at_any_point_is_finished_by_the_next(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
    place: str,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61001 + STOPS.index(place))
    perfect = PerfectReader(invoice)

    with monkeypatch.context() as patch:
        match place:
            case "before the check":
                patch.setattr(step, "check_document", stop)
            case "after the check":
                patch.setattr(step, "check_document", after(step.check_document))
            case "after the reading":
                patch.setattr(perfect, "read", after(perfect.read))
            case "after the values":
                patch.setattr(step, "save_values", after(step.save_values))
            case "after the sources":
                patch.setattr(step, "save_sources", after(step.save_sources))
            case _:
                patch.setattr(step, "match_invoice", after(step.match_invoice))
        with pytest.raises(StoppedError):
            process_next(perfect, OWN)
    after_the_stop = effects_of(admin, invoice_id), states_of(vera, invoice_id)
    too_early = process_next(perfect, OWN)
    end_every_turn(admin)
    finished = process_next(perfect, OWN)
    end_every_turn(admin)

    assert after_the_stop == ([0, 0, 0, 0], ["received"])
    assert too_early is None
    assert finished is not None
    assert process_next(perfect, OWN) is None
    assert states_of(vera, invoice_id) == ["received", "read", "approved"]
    assert effects_of(admin, invoice_id) == [1, 1, 1, 1]


def test_an_interrupted_run_gives_its_turn_back(
    delivery: TestClient,
    vera: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61011)
    perfect = PerfectReader(invoice)

    def interrupt(_pdf: bytes) -> None:
        raise KeyboardInterrupt

    for _ in range(MOST_TRIES + 1):
        with monkeypatch.context() as patch:
            patch.setattr(step, "check_document", interrupt)
            with pytest.raises(KeyboardInterrupt):
                process_next(perfect, OWN)

    assert process_next(perfect, OWN) is not None
    assert opened(vera, invoice_id)["state"] == "approved"


def test_two_workers_at_once_read_each_invoice_once(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    gateway: StandIn,
    reader: Reader,
) -> None:
    arrived = arrive(delivery, *range(61021, 61027))
    start = Barrier(2)

    def work(_: int) -> int:
        start.wait()
        count = 0
        while process_next(reader, OWN):
            count += 1
        return count

    with ThreadPoolExecutor(2) as pool:
        done = list(pool.map(work, range(2)))

    assert sum(done) == len(gateway.requests) == len(arrived)
    for invoice_id, _ in arrived:
        assert states_of(vera, invoice_id) == ["received", "read", "approved"]
        assert effects_of(admin, invoice_id) == [1, 1, 1, 1]


def test_a_supplier_without_an_address_is_shown_as_it_is_and_a_person_accepts(
    delivery: TestClient,
    vera: TestClient,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61028)
    only_required = Supplier(
        supplier_number=SUPPLIER.number,
        name=SUPPLIER.name,
        bank_account=SUPPLIER.bank_account,
    )
    with transaction("test caller") as connection:
        load_supplier(connection, only_required)

    process_next(PerfectReader(invoice), OWN)
    before = opened(vera, invoice_id)
    approved = approve(vera, invoice_id)

    assert before["review"]["reasons"] == ["unknown_text"]
    assert before["review"]["unknown_texts"] == [
        f"{SUPPLIER.street}, {SUPPLIER.town}",
        SUPPLIER.email,
    ]
    assert approved.json()["state"] == "approved"


def test_a_correction_does_not_hide_a_text_that_is_not_known(
    delivery: TestClient,
    vera: TestClient,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61029)
    process_next(PerfectReader(replace(invoice, number="PE26-1")), OWN)

    corrected = correct(vera, invoice_id, invoice_number=invoice.number)

    after = opened(vera, invoice_id)
    assert corrected.json()["state"] == "waiting_for_person"
    assert after["review"]["reasons"] == ["unknown_text"]
    assert after["review"]["unknown_texts"] == ["Invoice number", invoice.number]
    assert approve(vera, invoice_id).json()["state"] == "approved"


def test_a_worker_that_is_slower_than_its_turn_has_no_second_effect(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61031)
    slow, fast = PerfectReader(invoice), PerfectReader(invoice)
    read = slow.read

    def read_while_another_finishes(
        pdf: bytes,
        companies: Companies,
    ) -> InvoiceReading:
        end_every_turn(admin)
        assert process_next(fast, OWN) is not None
        return read(pdf, companies)

    monkeypatch.setattr(slow, "read", read_while_another_finishes)
    outcome = process_next(slow, OWN)

    assert outcome is not None
    assert outcome.about == "approved"
    assert states_of(vera, invoice_id) == ["received", "read", "approved"]
    assert effects_of(admin, invoice_id) == [1, 1, 1, 1]


def test_an_invoice_is_only_matched_with_the_suppliers_that_the_reader_knew(
    delivery: TestClient,
    vera: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed = "The names of the suppliers changed while the invoice was read. "

    def process(number: int, *, changes: int, turns: int) -> tuple[UUID, list[str]]:
        [arrived] = arrive(delivery, number)
        reader = PerfectReader(arrived.invoice)
        read = reader.read
        new = [f"Loaded {number} {change} Ltd" for change in range(changes)]
        known: list[tuple[str, ...]] = []

        def read_while_a_supplier_is_loaded(
            pdf: bytes,
            companies: Companies,
        ) -> InvoiceReading:
            assert set(new[: len(known)]) <= set(companies.supplier_names)
            for name in new[len(known) : len(known) + 1]:
                load_orders((replace(SUPPLIER, number=name, name=name),), ())
            known.append(companies.supplier_names)
            return read(pdf, companies)

        monkeypatch.setattr(reader, "read", read_while_a_supplier_is_loaded)
        outcomes = [process_next(reader, OWN) for _ in range(turns)]
        return arrived.id, [outcome.about for outcome in outcomes if outcome]

    _, after_one = process(61035, changes=1, turns=2)
    always, after_each = process(61036, changes=MOST_TRIES, turns=MOST_TRIES)

    assert after_one == [f"{changed}It is read again", "approved"]
    assert after_each == [
        *[f"{changed}It is read again"] * (MOST_TRIES - 1),
        f"{changed}waiting_for_person, supplier_missing",
    ]
    assert reasons_of(vera, always) == {"supplier_missing"}


def test_a_reader_that_is_down_is_tried_again_and_then_a_person_takes_over(
    delivery: TestClient,
    vera: TestClient,
    omar: TestClient,
    admin: psycopg.Connection,
) -> None:
    [arrived] = arrive(delivery, 61041)
    invoice_id = arrived.id
    down = FailingReader(NotReadError(WhyNotRead.GATEWAY_DOWN))
    pauses: list[float] = []

    for _ in PAUSES:
        assert process_next(down, OWN) is not None
        assert process_next(down, OWN) is None
        assert states_of(vera, invoice_id) == ["received"]
        [(pause,)] = admin.execute(
            """
            SELECT extract(epoch FROM not_before - now())
            FROM invoicing.reading_turns WHERE invoice_id = %s
            """,
            [invoice_id],
        )
        pauses.append(float(pause))
        end_every_turn(admin)
    assert process_next(down, OWN) is not None

    assert pauses == pytest.approx([p.total_seconds() for p in PAUSES], abs=10)
    assert reasons_of(vera, invoice_id) == NOTHING_READ | {"reader_did_not_answer"}
    assert opened(vera, invoice_id)["values"]["bank_accounts"] == [
        SUPPLIER.bank_account,
    ]
    corrected = fill_in(vera, arrived)
    by_vera = {"corrected_by": f"user {VERA}"}
    sources = opened(omar, invoice_id)["sources"]
    assert corrected.json()["state"] == "waiting_for_person"
    assert reasons_of(vera, invoice_id) == {"texts_not_checked"}
    assert approve(vera, invoice_id).json()["state"] == "approved"
    assert sources["total"] == sources["lines"][0]["amount"] == by_vera


def test_a_credit_note_whose_runs_all_died_can_only_be_rejected(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [arrived] = arrive(delivery, 61051, document=classic.Document.CREDIT_NOTE)
    perfect = PerfectReader(arrived.invoice)

    with monkeypatch.context() as patch:
        patch.setattr(perfect, "read", stop)
        for _ in range(MOST_TRIES):
            with pytest.raises(StoppedError):
                process_next(perfect, OWN)
            end_every_turn(admin)
        assert process_next(perfect, OWN) is not None
    reasons = reasons_of(vera, arrived.id)
    fill_in(vera, arrived)
    approved = approve(vera, arrived.id)

    assert approved.status_code == 409
    assert "credit_note" in approved.json()["detail"]
    assert reasons >= NOTHING_READ | {"reader_did_not_answer", "credit_note"}
    after = opened(vera, arrived.id)
    assert after["state"] == "waiting_for_person"
    assert after["review"]["can_only_be_rejected"]


def test_a_file_that_cannot_be_checked_goes_to_no_person_until_it_is_checked(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [arrived] = arrive(delivery, 61052)
    perfect = PerfectReader(arrived.invoice)
    told: list[str] = []

    with monkeypatch.context() as patch:
        patch.setattr(step, "check_document", fail)
        for _ in range(MOST_TRIES + 1):
            outcome = process_next(perfect, OWN)
            assert outcome is not None
            assert outcome.is_put_off
            told.append(outcome.about)
            end_every_turn(admin)
    states = states_of(vera, arrived.id)
    assert process_next(perfect, OWN) is not None

    not_checked = (
        "It stopped with ValueError. The file is not checked, so no person gets the"
        " invoice yet. The next try is in 2:00:00"
    )
    assert told[-3:] == [
        "It stopped with ValueError. Try 4 of 5, the next one in 2:00:00",
        not_checked,
        not_checked,
    ]
    assert states == ["received"]
    assert reasons_of(vera, arrived.id) == NOTHING_READ | {"reader_did_not_answer"}


def test_a_page_with_its_crop_box_outside_it_goes_to_a_person_at_once(
    delivery: TestClient,
    vera: TestClient,
) -> None:
    invoice = an_invoice(61054)
    order = model.PurchaseOrder(
        invoice.order_number,
        SUPPLIER.number,
        invoice.date,
        invoice.currency,
        invoice.lines,
    )
    load_orders((SUPPLIER,), (order,))
    outside = b"/CropBox [ 1000 1000 1200 1200 ] /MediaBox"
    pdf = drawn(invoice).replace(b"/MediaBox", outside)
    sent = delivery.post("/emails", json=email(("outside.pdf", pdf)))
    [[invoice_id]] = invoice_ids(sent)

    outcome = process_next(PerfectReader(invoice), OWN)

    assert outcome is not None
    assert not outcome.is_put_off
    assert states_of(vera, invoice_id) == ["received", "read", "waiting_for_person"]
    assert reasons_of(vera, invoice_id) == {
        "document_not_checked",
        "bank_account_not_known",
        "unknown_text",
    }
    page = vera.get(f"/invoices/{invoice_id}/pages/1")
    assert page.status_code == 409
    assert "The file says that the page has no area to show." in page.json()["detail"]


def test_a_credit_note_whose_check_never_finishes_can_only_be_rejected(
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [arrived] = arrive(delivery, 61053, document=classic.Document.CREDIT_NOTE)
    perfect = PerfectReader(arrived.invoice)
    start = SpawnProcess.start
    told: list[str] = []

    def start_and_kill(process: SpawnProcess) -> None:
        start(process)
        process.kill()

    monkeypatch.setattr(SpawnProcess, "start", start_and_kill)
    for tries in range(1, TRIES_TO_CHECK + 1):
        assert states_of(vera, arrived.id) == ["received"], tries
        outcome = process_next(perfect, OWN)
        assert outcome is not None
        told.append(outcome.about)
        end_every_turn(admin)
    reasons = opened(vera, arrived.id)["review"]["reasons"]
    fill_in(vera, arrived)
    approved = approve(vera, arrived.id)
    review = opened(vera, arrived.id)["review"]

    stopped = "The process that opens the PDF stopped before it was done."
    not_checked = (
        f"{stopped} The file is not checked, so no person gets the invoice yet. The"
        " next try is in 2:00:00"
    )
    handed_over = f"{stopped} waiting_for_person, {', '.join(reasons)}"
    assert told[-2:] == [not_checked, handed_over]
    assert not perfect.is_asked
    assert set(reasons) == NOTHING_READ | {
        "check_not_finished",
        "bank_account_not_known",
    }
    assert approved.status_code == 409
    assert "check_not_finished" in approved.json()["detail"]
    assert review["can_only_be_rejected"]
    assert reject(vera, arrived.id, "Not checked").json()["state"] == "rejected"


@pytest.mark.parametrize("broken", ["reader", "saving"])
def test_a_fault_in_the_program_keeps_what_the_check_found(
    broken: str,
    delivery: TestClient,
    vera: TestClient,
    admin: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load_orders((SUPPLIER,), ())
    sheet = Sheet()
    invoice = an_invoice(61096 if broken == "reader" else 61097)
    classic.draw(sheet, invoice, classic.Document.CREDIT_NOTE)
    file = ("credit-note.pdf", sheet.finish())
    [invoice_id] = invoice_ids(delivery.post("/emails", json=email(file)))[0]
    reader: Reader = PerfectReader(invoice)
    if broken == "reader":
        reader = FailingReader(OSError(28, "No space left on device"))
    else:
        monkeypatch.setattr(step, "take_from", fail)

    for _ in range(MOST_TRIES):
        assert process_next(reader, OWN) is not None
        end_every_turn(admin)

    reasons = reasons_of(vera, invoice_id)
    assert reasons >= {"credit_note", "reader_did_not_answer"}
    assert "document_not_checked" not in reasons


def test_an_answer_that_cannot_be_used_goes_to_a_person_at_once(
    delivery: TestClient,
    vera: TestClient,
    gateway: StandIn,
) -> None:
    gateway.reply = always(completion("Certainly! Here is the invoice."))
    [(invoice_id, _)] = arrive(delivery, 61061)

    main(ARGUMENTS)

    assert reasons_of(vera, invoice_id) == NOTHING_READ | {"reader_cannot_read"}


@pytest.mark.parametrize(
    "case",
    [
        (61071, refusal(401, "invalid_api_key"), "Correct the settings"),
        (61072, refusal(503, "overloaded"), "received and not done"),
    ],
)
def test_no_key_and_no_text_of_the_invoice_is_printed(
    delivery: TestClient,
    vera: TestClient,
    gateway: StandIn,
    capfd: pytest.CaptureFixture[str],
    case: tuple[int, Reply, str],
) -> None:
    number, reply, printed = case
    gateway.reply = always(reply)
    arrived = arrive(delivery, number, number + 10)
    first, second = sorted(arrived, key=attrgetter("id"))

    with pytest.raises(SystemExit) as stopped:
        main(ARGUMENTS)

    output = "".join(capfd.readouterr())
    assert printed in f"{stopped.value.code}"
    assert str(first.id) in output
    is_settings = printed.startswith("Correct")
    assert (str(second.id) in output) is not is_settings
    for hidden in (KEY, SUPPLIER.name, first.invoice.number, LINE.description):
        assert hidden not in output + str(stopped.value.code)
    assert states_of(vera, first.id) == ["received"]


def test_a_program_that_leaves_an_invoice_to_another_one_ends_without_a_fault(
    delivery: TestClient,
    vera: TestClient,
    gateway: StandIn,
    capfd: pytest.CaptureFixture[str],
) -> None:
    arrived = arrive(delivery, 61083, 61084)
    first, second = sorted(arrived, key=attrgetter("id"))
    with transaction("another program") as connection:
        assert take_turn(connection) == Turn(first.id, 1)

    main(ARGUMENTS)

    assert "1 received and not done" in capfd.readouterr().err
    assert len(gateway.requests) == 1
    assert states_of(vera, first.id) == ["received"]
    assert states_of(vera, second.id) == ["received", "read", "approved"]


def test_a_fault_in_the_program_is_tried_again_without_its_text(
    delivery: TestClient,
    vera: TestClient,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61091)

    outcome = process_next(FailingReader(ValueError(invoice.number)), OWN)

    assert outcome is not None
    assert "ValueError" in outcome.about
    assert invoice.number not in outcome.about
    assert states_of(vera, invoice_id) == ["received"]


def test_the_sources_follow_the_access_to_the_invoice(
    delivery: TestClient,
    vera: TestClient,
    omar: TestClient,
) -> None:
    [(invoice_id, invoice)] = arrive(delivery, 61101)
    wrong = replace(invoice, tax_percent=30)
    unseen = omar.get(f"/invoices/{invoice_id}")

    assert process_next(PerfectReader(wrong), OWN) is not None
    before = opened(omar, invoice_id)
    correct(vera, invoice_id, tax="16.00", total="97.00")
    after_it = opened(omar, invoice_id)

    by_vera = {"corrected_by": f"user {VERA}"}
    place = {"page": 1, "left": 50, "bottom": 700, "right": 90, "top": 710}
    assert unseen.status_code == 404
    assert before["review"]["reasons"] == ["unknown_text", "tax_too_high"]
    assert before["sources"]["total"] == {"places": [place], "confidence": "medium"}
    assert after_it["sources"] == before["sources"] | {
        "tax": by_vera,
        "total": by_vera,
    }
    assert approve(omar, invoice_id).status_code == 409


def test_a_turn_is_longer_than_the_check_and_a_reading_take() -> None:
    longest_check, longest_reading = 10, 10 + 130

    assert LONGEST_TURN.total_seconds() > 1.5 * (longest_check + longest_reading)

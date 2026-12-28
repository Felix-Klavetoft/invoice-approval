import re

import pytest

from integration.power_app import (
    APP,
    NAMED_FORMULAS,
    SCREENS,
    app_properties,
    named_formulas,
    read_screen,
)
from invoice_approval.approval_page.words import REASONS, STATES, WHY_MISSING
from tests import callers
from tests.test_microsoft_files import operations
from tests.test_work_connector import WORK
lazy from integration.power_app import Screen

APP_SCREENS = {name: read_screen(name) for name in SCREENS}
FILES = {
    path.name: path.read_text(encoding="utf-8").rstrip("\n")
    for path in (APP / "formulas").iterdir()
}
WORD = re.compile(r'\{code: "(\w+)", text: "([^"]*)"\}')


EVENTS = {
    "WaitingScreen": {
        "OnVisible": "load-waiting",
        "LoadAgain.OnSelect": "load-waiting",
        "OpenInvoice.OnSelect": "choose-invoice",
    },
    "InvoiceScreen": {
        "OnVisible": "open-invoice",
        "PageButtonInvoice.OnSelect": "show-page",
        "ToWaiting.OnSelect": "leave-invoice",
        "AcceptReason.OnCheck": "tick-reason",
        "AcceptReason.OnUncheck": "tick-reason",
        "Correct.OnSelect": "start-correction",
        "Approve.OnSelect": "approve",
        "RejectReason.OnChange": "write-reason",
        "Reject.OnSelect": "reject",
        "OpenAgain.OnSelect": "open-invoice",
    },
    "CorrectionScreen": {
        "PageButtonCorrection.OnSelect": "show-page",
        "ValueInput.OnChange": "change-value",
        "DescriptionInput.OnChange": "change-line",
        "QuantityInput.OnChange": "change-line",
        "UnitPriceInput.OnChange": "change-line",
        "AmountInput.OnChange": "change-line",
        "RemoveLine.OnSelect": "remove-line",
        "SaveCorrection.OnSelect": "save-correction",
        "AddLine.OnSelect": "add-line",
        "LeaveCorrection.OnSelect": "leave-correction",
    },
}


def events_of(screen: Screen) -> dict[str, str]:
    of_controls = {
        f"{control.name}.{name}": formula
        for control in screen.controls.values()
        for name, formula in control.formulas.items()
    }
    return {
        name: formula
        for name, formula in (screen.formulas | of_controls).items()
        if name.rpartition(".")[2].startswith("On")
    }


def test_each_event_has_the_formula_of_its_file() -> None:
    assert {name: events_of(screen) for name, screen in APP_SCREENS.items()} == {
        screen: {event: FILES[f"{file}.fx"] for event, file in events.items()}
        for screen, events in EVENTS.items()
    }
    used = {f"{file}.fx" for events in EVENTS.values() for file in events.values()}
    assert used == FILES.keys() - {NAMED_FORMULAS.name}


def test_the_back_gesture_is_turned_off_and_the_guide_says_so() -> None:
    assert app_properties() == {"BackEnabled": "false"}
    guide = (APP.parents[1] / "docs" / "microsoft-run.md").read_text(encoding="utf-8")
    assert "`BackEnabled` of **App** to `false`" in guide


def test_each_operation_the_app_calls_is_in_the_connector_and_the_core() -> None:
    in_connector = {
        WORK["paths"][path][method]["operationId"].replace("_", ""): (path, method)
        for path, method in operations(WORK)
    }
    connector = WORK["info"]["title"].replace(" ", "")
    call = re.compile(rf"\b{connector}\.(\w+)\(")
    called = set(call.findall("\n".join(FILES.values())))
    core = operations(callers.live_app("http://127.0.0.1:9").openapi())

    assert called == {
        "getwaitinginvoicesinvoiceswaitingget",
        "OpenInvoice",
        "ShowPage",
        "CorrectInvoice",
        "ApproveInvoice",
        "RejectInvoice",
    }
    assert {in_connector[name] for name in called} <= set(core)


def test_no_formula_outside_the_files_calls_the_core() -> None:
    for screen in APP_SCREENS.values():
        for control in screen.controls.values():
            for name, formula in control.formulas.items():
                assert name.startswith("On") or "Work." not in formula


@pytest.mark.parametrize(
    ("table", "words"),
    [
        ("StateWords", STATES),
        ("MissingWords", WHY_MISSING),
        ("ReasonWords", REASONS),
    ],
)
def test_the_app_has_the_words_of_the_approval_page(
    table: str,
    words: dict[str, str],
) -> None:
    assert dict(WORD.findall(named_formulas()[table])) == words


def test_each_control_and_screen_that_a_formula_names_exists() -> None:
    names = [name for screen in APP_SCREENS.values() for name in screen.controls]
    assert len(names) == len(set(names))

    for screen in APP_SCREENS.values():
        formulas = [screen.formulas]
        formulas += [control.formulas for control in screen.controls.values()]
        text = "\n".join(formula for each in formulas for formula in each.values())
        read = set(re.findall(r"\b(\w+)\.(?:Text|Value)\b", text)) - {"ThisItem"}

        assert read | set(re.findall(r"\bSelect\((\w+)\)", text)) <= set(
            screen.controls,
        )
        assert set(re.findall(r"\bNavigate\((\w+)\)", text)) <= set(SCREENS)

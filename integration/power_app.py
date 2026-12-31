import re
from pathlib import Path
from typing import Any, NamedTuple
lazy from collections.abc import Iterator

import yaml

lazy from integration.power_fx import PowerFx

APP = Path(__file__).parents[1] / "microsoft" / "app"
NAMED_FORMULAS = APP / "formulas" / "named-formulas.fx"
NAMED = re.compile(r"^(\w+) = (.*?);$", re.MULTILINE | re.DOTALL)
APP_OBJECT = APP / "App.pa.yaml"
SCREENS = ("WaitingScreen", "InvoiceScreen", "CorrectionScreen")
WORDS_OF_THE_HOST = """
    DisplayMode: {Edit: "Edit", Disabled: "Disabled"},
    FontWeight: {Bold: "Bold"},
    ImagePosition: {Fit: "Fit"},
    Overflow: {Scroll: "Scroll"}
"""
VARIABLES = {
    "App": '{ActiveScreen: ""}',
    "Waiting": "Work.getwaitinginvoicesinvoiceswaitingget()",
    "ListProblem": '""',
    "InvoiceId": '""',
    "Opening": "0",
    "Opened": 'Work.OpenInvoice("")',
    "Shown": 'Work.ShowPage("", 1)',
    "NoPage": '""',
    "Reasons": '[{code: "", acceptable: true, accepted: true}]',
    "RejectBecause": '""',
    "Draft": '{id: Opened.id, version: Opened.version, title: ""}',
    "DraftValues": '[{name: "", label: "", text: ""}]',
    "Saving": "false",
    "DraftLines": """[{
        number: 1, description: "", quantity: "", unit_price: "", amount: ""
    }]""",
    "Notice": '""',
    "Problem": '""',
    "CoreAnswer": '""',
}

type Json = Any


class Control(NamedTuple):
    name: str
    formulas: dict[str, str]
    gallery: str | None


def formulas_of(properties: dict[str, str]) -> dict[str, str]:
    return {name: text.removeprefix("=") for name, text in properties.items()}


def controls_in(children: list[Json], gallery: str | None = None) -> Iterator[Control]:
    for child in children:
        for name, control in child.items():
            yield Control(name, formulas_of(control["Properties"]), gallery)
            yield from controls_in(control.get("Children", []), name)


class Screen(NamedTuple):
    formulas: dict[str, str]
    controls: dict[str, Control]


def read_screen(name: str) -> Screen:
    file = APP / "screens" / f"{name}.pa.yaml"
    screen = yaml.safe_load(file.read_text(encoding="utf-8"))["Screens"][name]
    return Screen(
        formulas_of(screen.get("Properties", {})),
        {control.name: control for control in controls_in(screen["Children"])},
    )


def app_properties() -> dict[str, str]:
    file = yaml.safe_load(APP_OBJECT.read_text(encoding="utf-8"))
    return formulas_of(file["App"]["Properties"])


def named_formulas() -> dict[str, str]:
    return dict(NAMED.findall(NAMED_FORMULAS.read_text(encoding="utf-8")))


def quoted(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


class PowerApp:
    def __init__(self, program: PowerFx) -> None:
        self._program = program
        self._screens = {name: read_screen(name) for name in SCREENS}
        for name, like in VARIABLES.items():
            program.make_variable(name, like)
        for name, formula in named_formulas().items():
            program.name_formula(name, formula)
        self.screen = ""
        self.back_enabled = app_properties()["BackEnabled"] != "false"
        self._earlier: list[str] = []
        self._show(SCREENS[0])

    def rows(self, gallery: str) -> int:
        items = self._control(gallery).formulas["Items"]
        return self._program.value(f"CountRows({items})")

    def sees(self, control: str, row: int = 1, what: str = "Text") -> Json:
        if not self._is_true(control, "Visible", row):
            return None
        return self._value(self._control(control), what, row)

    def look_at_everything(self) -> None:
        for control in self._screens[self.screen].controls.values():
            for row in range(1, self._rows_around(control) + 1):
                for name in control.formulas:
                    if not name.startswith("On"):
                        self._value(control, name, row)

    def can_use(self, control: str, row: int = 1) -> bool:
        return (
            self._is_true(control, "Visible", row)
            and self.sees(control, row, "DisplayMode") != "Disabled"
        )

    def click(self, control: str, row: int = 1) -> None:
        self._use(control, "OnSelect", row)

    def tick(self, control: str, row: int = 1) -> None:
        self._use(control, "OnCheck", row, "{Value: true}")

    def write(self, control: str, text: str, row: int = 1) -> None:
        self._use(control, "OnChange", row, f"{{Text: {quoted(text)}}}")

    def go_back(self) -> None:
        if not self.back_enabled:
            message = f"The back gesture leaves the app from {self.screen}."
            raise ValueError(message)
        self._show(self._earlier.pop())

    def hold(self, path: str) -> None:
        self._program.hold(path)

    def late_answer_arrives(self) -> None:
        self._follow(self._program.release())

    def _control(self, name: str) -> Control:
        return self._screens[self.screen].controls[name]

    def _rows_around(self, control: Control) -> int:
        return 1 if control.gallery is None else self.rows(control.gallery)

    def _is_true(self, name: str, what: str, row: int) -> bool:
        control = self._control(name)
        around = control.gallery is None or self._is_true(control.gallery, what, row)
        return around and self._value(control, what, row) is not False

    def _value(self, control: Control, name: str, row: int) -> Json:
        formula = control.formulas.get(name)
        if formula is None:
            return None
        return self._program.value(self._in_place(formula, control.gallery, row))

    def _use(self, name: str, event: str, row: int, now: str | None = None) -> None:
        if not self.can_use(name, row):
            message = f"A person cannot use {name} in row {row} of {self.screen}."
            raise ValueError(message)
        control = self._control(name)
        inputs = {} if now is None else {name: now}
        formula = control.formulas[event]
        self._run(self._in_place(formula, control.gallery, row, inputs))

    def _show(self, screen: str) -> None:
        self.screen = screen
        self._run(f"Set(App, {{ActiveScreen: {quoted(screen)}}})")
        if formula := self._screens[screen].formulas.get("OnVisible"):
            self._run(self._in_place(formula))

    def _run(self, formula: str) -> None:
        self._follow(self._program.host_calls(formula))

    def _follow(self, calls: list[str]) -> None:
        for call in calls:
            match call.split():
                case ["Navigate", screen]:
                    self._earlier.append(self.screen)
                    self._show(screen)
                case ["Select", control]:
                    selected = self._control(control)
                    self._run(self._in_place(selected.formulas["OnSelect"]))
                case _:
                    raise ValueError(call)

    def _in_place(
        self,
        formula: str,
        gallery: str | None = None,
        row: int = 1,
        changed: dict[str, str] | None = None,
    ) -> str:
        controls = self._screens[self.screen].controls.values()
        inputs = {
            control.name: f"{{{value}: {control.formulas['Default']}}}"
            for control in controls
            for value in ("Text", "Value")
            if f"{control.name}.{value}" in formula
        } | (changed or {})
        names = {name: quoted(name) for name in SCREENS} | {
            control.name: quoted(control.name)
            for control in controls
            if f"Select({control.name})" in formula
        }
        within = ", ".join(f"{name}: {value}" for name, value in names.items())
        placed = f"With({{{within}, {WORDS_OF_THE_HOST}}}, {formula})"
        if inputs:
            within = ", ".join(f"{name}: {value}" for name, value in inputs.items())
            placed = f"With({{{within}}}, {placed})"
        if gallery is not None:
            items = self._control(gallery).formulas["Items"]
            placed = f"With({{ThisItem: Index({items}, {row})}}, {placed})"
        return placed

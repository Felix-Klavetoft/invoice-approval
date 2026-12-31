from pathlib import Path
from typing import Any

import pytest
import yaml

from invoice_approval.status_agent.copilot_studio import TEXTS_FOR_A_CHAT, TODAY, main
from invoice_approval.status_agent.files import INSTRUCTIONS, REPLIES, TOOLS
from tests import callers
from tests.os_errors import as_an_os_error_shows
from tests.test_microsoft_files import shape

ROOT = Path(__file__).parents[1]
AGENT = ROOT / "microsoft" / "agent"

type Yaml = dict[str, Any]


def texts_in(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
        for path in folder.rglob("*")
        if path.is_file()
    }


def read(name: str) -> Yaml:
    return yaml.safe_load((AGENT / name).read_text(encoding="utf-8"))


def test_the_saved_files_are_the_ones_the_program_writes(tmp_path: Path) -> None:
    main([str(tmp_path)])

    assert texts_in(AGENT) == texts_in(tmp_path)


def test_a_folder_that_cannot_be_used_is_named(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("mine", encoding="utf-8")

    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "file" / "agent")])

    reason = str(stopped.value)
    assert reason.startswith("Not all the files are written. [")
    assert as_an_os_error_shows(tmp_path / "file") in reason


def test_the_agent_has_the_instructions_and_todays_date() -> None:
    assert read("agent.mcs.yml")["instructions"] == f"{INSTRUCTIONS}\n{TODAY}\n"


@pytest.mark.parametrize("name", REPLIES)
def test_a_topic_sends_the_fixed_answer(name: str) -> None:
    topic = read(f"topics/{name}.mcs.yml")
    [step] = topic["beginDialog"]["actions"]

    assert topic["modelDescription"] == REPLIES[name].when
    assert step["kind"] == "SendActivity"
    if name == "cannot_change":
        assert step["activity"].startswith("I can only read.")
        assert "docs/" not in step["activity"]
    else:
        assert step["activity"] == REPLIES[name].text


def test_copilot_studio_reads_no_text_as_a_formula() -> None:
    texts = [INSTRUCTIONS, *TEXTS_FOR_A_CHAT.values()]
    texts += [text for reply in REPLIES.values() for text in (reply.when, reply.text)]

    assert not any("{" in text or text.startswith("=") for text in texts)


@pytest.mark.parametrize("name", TOOLS)
def test_a_tool_is_its_reading_operation_in_the_core(name: str) -> None:
    core = callers.live_app("http://127.0.0.1:9").openapi()
    tool = read(f"actions/{name}.mcs.yml")
    inputs = tool.get("inputs", [])
    operation = core["paths"][TOOLS[name].path]["get"]
    in_core = {field["name"]: field for field in operation.get("parameters", [])}

    assert tool["modelDescription"] == TOOLS[name].description
    assert tool["action"]["operationId"] == operation["operationId"]
    assert {field["propertyName"]: field["shouldPromptUser"] for field in inputs} == {
        name: field["required"] for name, field in in_core.items()
    }
    for field in inputs:
        states = shape(in_core[field["propertyName"]]["schema"], core).get("enum", [])
        choices = f" It is one of {', '.join(states)}." if states else ""
        source = TOOLS[name].parameters.properties[field["propertyName"]]
        assert field["description"] == source.description + choices


@pytest.mark.parametrize("name", TOOLS)
def test_a_tool_uses_the_connection_of_the_person_who_asks(name: str) -> None:
    action = read(f"actions/{name}.mcs.yml")["action"]

    assert action["connectionProperties"] == {"mode": "Invoker"}


def test_the_document_labels_every_file() -> None:
    text = (ROOT / "docs" / "status-agent.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| `microsoft/")]

    assert {row.split(" | ")[0].strip("| `") for row in rows} == {
        f"microsoft/agent/{name}" for name in texts_in(AGENT)
    }
    assert all(row.split(" | ")[1] == "Checked only as a file" for row in rows)

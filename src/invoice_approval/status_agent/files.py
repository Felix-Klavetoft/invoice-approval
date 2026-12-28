from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

FOLDER = Path(__file__).parent


class FromFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Parameter(FromFile):
    type: Literal["string"] = "string"
    description: str
    enum: tuple[str, ...] | None = None
    format: Literal["date"] | None = None


class Parameters(FromFile):
    type: Literal["object"] = "object"
    properties: dict[str, Parameter]
    required: tuple[str, ...] = ()


class Tool(FromFile):
    name: str
    description: str
    path: str
    parameters: Parameters


class Reply(FromFile):
    name: str
    when: str
    text: str


def read_file(name: str) -> str:
    return (FOLDER / name).read_text(encoding="utf-8")


INSTRUCTIONS = read_file("instructions.md")
TOOLS = {
    tool.name: tool
    for tool in TypeAdapter(tuple[Tool, ...]).validate_json(read_file("tools.json"))
}
REPLIES = {
    reply.name: reply
    for reply in TypeAdapter(tuple[Reply, ...]).validate_json(read_file("replies.json"))
}

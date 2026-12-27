"""The description of every message, from which the TypeScript types are generated.

FastAPI describes the REST messages by itself, but not those of the WebSocket. They are added here.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import JsonSchemaMode, models_json_schema

from aircraft.api.main import create_app
from aircraft.contracts.commands import (
    AssistCommand,
    ControlCommand,
    PauseCommand,
    ResumeCommand,
    SetSpeedCommand,
    StopCommand,
)
from aircraft.contracts.events import ErrorReply, Event
from aircraft.contracts.live import FuelTotals, PlayerEvent, PlayerSnapshot, RunStatus
from aircraft.contracts.recording import RecordingHeader, RunResult
from aircraft.contracts.snapshot import Snapshot

SCHEMA_FILE = Path(__file__).parents[3] / "frontend" / "src" / "types" / "openapi.json"

LIVE_MESSAGES: dict[str, tuple[JsonSchemaMode, tuple[type[BaseModel], ...]]] = {
    "SpectatorMessage": ("serialization", (Snapshot, Event, FuelTotals, RunStatus, ErrorReply)),
    "PlayerMessage": ("serialization", (PlayerSnapshot, PlayerEvent, RunStatus, ErrorReply)),
    "RecordingLine": ("serialization", (RecordingHeader, Snapshot, Event, RunResult)),
    "Command": (
        "validation",
        (
            ControlCommand,
            AssistCommand,
            PauseCommand,
            ResumeCommand,
            StopCommand,
            SetSpeedCommand,
        ),
    ),
}
"""What each WebSocket sends and accepts (section 18.2), and the lines of a recording (17.2)."""


def build_schema() -> dict[str, Any]:
    schema = create_app().openapi()
    components = schema["components"]["schemas"]
    for name, (mode, models) in LIVE_MESSAGES.items():
        _, described = models_json_schema(
            [(model, mode) for model in models], ref_template="#/components/schemas/{model}"
        )
        for part, definition in described["$defs"].items():
            if components.setdefault(part, definition) != definition:
                raise ValueError(f"{part} is described in two different ways")
        components[name] = {
            "anyOf": [{"$ref": f"#/components/schemas/{model.__name__}"} for model in models]
        }
    return schema


def write_schema(path: Path = SCHEMA_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build_schema(), indent=1, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")

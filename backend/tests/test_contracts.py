"""The JSON messages. The examples come straight from PROJECT.md section 8."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from aircraft.contracts.commands import COMMAND, Command
from aircraft.contracts.events import ErrorReply, Event
from aircraft.contracts.run_request import RunRequest
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Contact, Snapshot

PROJECT = (Path(__file__).parents[2] / "PROJECT.md").read_text(encoding="utf-8")
SECTION_8 = PROJECT.split("\n## 8. JSON contracts")[1].split("\n## 9.")[0]
EXAMPLES: list[dict[str, Any]] = [
    json.loads(block) for block in re.findall(r"```json\n(.*?)```", SECTION_8, re.DOTALL)
]
MODELS: list[Any] = [
    TypeAdapter(Scenario),
    TypeAdapter(RunRequest),
    TypeAdapter(Snapshot),
    TypeAdapter(Contact),
    COMMAND,
    COMMAND,
    COMMAND,
    TypeAdapter(Event),
    TypeAdapter(ErrorReply),
]


def parse(model: Any, value: object) -> Any:  # noqa: ANN401
    return model.validate_json(json.dumps(value))


@pytest.mark.parametrize(("model", "example"), list(zip(MODELS, EXAMPLES, strict=True)))
def test_every_example_in_project_md(model: Any, example: dict[str, Any]) -> None:  # noqa: ANN401
    message = parse(model, example)
    assert json.loads(message.model_dump_json()) == example

    with pytest.raises(ValidationError, match="surprise"):
        parse(model, example | {"surprise": 1})
    for name in example:
        if type(message).model_fields[name].is_required():
            missing = {key: value for key, value in example.items() if key != name}
            with pytest.raises(ValidationError):
                parse(model, missing)


@pytest.mark.parametrize(
    "command",
    [
        {"type": "resume"},
        {"type": "stop"},
        {"type": "set_speed", "speed": 0.5},
        {"type": "set_speed", "speed": 8},
    ],
)
def test_other_commands(command: dict[str, Any]) -> None:
    parsed: Command = parse(COMMAND, command)
    assert parsed.type == command["type"]


CONTROL = EXAMPLES[4]


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "teleport", "lat": 1, "lon": 2},
        {"type": "set_speed", "speed": 9},
        {"type": "set_speed", "speed": 0.4},
        {"type": "pause", "aircraft": "A"},
        CONTROL | {"pitch": 1.1},
        CONTROL | {"throttle": -0.1},
        CONTROL | {"aircraft": "C"},
        CONTROL | {"roll": "0.5"},
        CONTROL | {"input_seq": 1.5},
        CONTROL | {"yaw": float("nan")},
    ],
)
def test_bad_commands_are_rejected(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        parse(COMMAND, bad)


def test_run_request_rules() -> None:
    request = EXAMPLES[1]
    human = {"A": {"type": "human"}, "B": {"type": "rules"}}
    model = TypeAdapter(RunRequest)
    assert parse(model, request | {"pilots": human}).pilots["A"].type == "human"
    for bad, message in (
        ({"pilots": human, "speed": 2}, "speed must be 1"),
        ({"pilots": {}}, "pilots"),
        ({"pilots": {"A": {"type": "model"}}}, "model_id"),
        ({"scenario_id": "../secret"}, "scenario_id"),
        ({"seed": -1}, "seed"),
    ):
        with pytest.raises(ValidationError, match=message):
            parse(model, request | bad)


def test_events_need_a_known_name_and_may_be_about_the_whole_run() -> None:
    event = {"type": "event", "sim_time_s": 5, "name": "run_ended"}
    assert parse(TypeAdapter(Event), event).aircraft is None
    with pytest.raises(ValidationError, match="name"):
        parse(TypeAdapter(Event), event | {"name": "won"})


def test_messages_cannot_be_changed() -> None:
    scenario: Scenario = parse(TypeAdapter(Scenario), EXAMPLES[0])
    with pytest.raises(ValidationError, match="frozen"):
        scenario.name = "changed"

"""Messages from the browser to the server (section 8.4). None of them can set a position."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from aircraft.contracts.base import AircraftId, Message
from aircraft.contracts.run_request import RunSpeed

StickPosition = Annotated[float, Field(ge=-1, le=1)]
InputNumber = Annotated[int, Field(ge=0)]


class ControlCommand(Message):
    """Direct flying. Positive pitch is nose up here; the server flips the sign for JSBSim."""

    type: Literal["control"]
    aircraft: AircraftId
    input_seq: InputNumber
    pitch: StickPosition
    roll: StickPosition
    yaw: StickPosition
    throttle: Annotated[float, Field(ge=0, le=1)]


class AssistCommand(Message):
    """Assisted flying. The Flight Controller limits values that are too large."""

    type: Literal["assist"]
    aircraft: AircraftId
    input_seq: InputNumber
    bank_deg: float
    climb_mps: float
    speed_mps: float


class PauseCommand(Message):
    type: Literal["pause"]


class ResumeCommand(Message):
    type: Literal["resume"]


class StopCommand(Message):
    type: Literal["stop"]


class SetSpeedCommand(Message):
    type: Literal["set_speed"]
    speed: RunSpeed


Command = Annotated[
    ControlCommand | AssistCommand | PauseCommand | ResumeCommand | StopCommand | SetSpeedCommand,
    Field(discriminator="type"),
]
COMMAND: TypeAdapter[Command] = TypeAdapter(Command)
"""Reads any command: COMMAND.validate_json(text)."""

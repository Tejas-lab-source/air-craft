"""The lines of a recording (PROJECT.md section 17.2): header, then messages, then result."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from aircraft.contracts.base import AircraftId, Message, SafeId
from aircraft.contracts.events import Event
from aircraft.contracts.run_request import PilotChoice
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot

NotNegative = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]

EndReason = Literal[
    "all_finished",
    "crashed",
    "collision",
    "left_map",
    "fuel_empty",
    "time_limit",
    "stopped",
    "simulation_error",
]


class RecordingHeader(Message):
    """Everything needed to repeat the run."""

    type: Literal["header"]
    version: Literal[1]
    run_id: SafeId
    scenario: Scenario
    pilots: dict[AircraftId, PilotChoice]
    seed: Count
    afterburner: bool
    versions: dict[str, str]
    git_commit: str | None


class Leg(Message):
    """The flight to one waypoint. The last leg of a run may be unfinished."""

    waypoint: Count
    reached: bool
    time_s: NotNegative
    fuel_kg: NotNegative


class AircraftResult(Message):
    """Counted until this jet finished its course, or until the run ended."""

    id: AircraftId
    finished: bool
    waypoints_reached: Count
    waypoints_total: Count
    time_s: NotNegative
    fuel_used_kg: NotNegative
    legs: tuple[Leg, ...]
    own_contact_s: NotNegative
    """How long its own radar gave a contact, in the whole run."""
    carrier_contact_s: NotNegative


class RunResult(Message):
    type: Literal["result"]
    version: Literal[1]
    reason: EndReason
    winner: AircraftId | None
    sim_time_s: NotNegative
    closest_distance_m: NotNegative | None
    """Between the two jets. None when only one jet flew."""
    aircraft: tuple[AircraftResult, ...]


RecordingLine = Annotated[
    RecordingHeader | Snapshot | Event | RunResult, Field(discriminator="type")
]
RECORDING_LINE: TypeAdapter[RecordingLine] = TypeAdapter(RecordingLine)

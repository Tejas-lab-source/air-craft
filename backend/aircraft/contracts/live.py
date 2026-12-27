"""Messages of a live run that are not in a recording, and what a player may see."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Heading, Latitude, Longitude, Message
from aircraft.contracts.events import EventName
from aircraft.contracts.snapshot import Contact, Surfaces, TargetView

NotNegative = Annotated[float, Field(ge=0)]

RunState = Literal[
    "starting", "waiting_for_player", "running", "paused", "finished", "stopped", "failed"
]


class RunStatus(Message):
    """Sent when something about the run itself changes, not about an aircraft."""

    type: Literal["status"]
    state: RunState
    speed: float
    slower_than_real_time: bool


class JetLegs(Message):
    id: AircraftId
    legs_kg: tuple[NotNegative, ...]
    """Fuel burned on each finished leg, added up at every physics step. The leg that is being
    flown is not in it: it is the fuel at the start, minus these, minus the fuel left now."""


class FuelTotals(Message):
    """Sent to spectators when they connect, and after every waypoint."""

    type: Literal["fuel"]
    aircraft: tuple[JetLegs, ...]


class PlayerAircraft(Message):
    """The player's own jet. Every field is listed on purpose: see api/view_filter.py."""

    id: AircraftId
    lat: Latitude
    lon: Longitude
    alt_m: float
    heading_deg: Heading
    pitch_deg: float
    roll_deg: float
    speed_mps: NotNegative
    climb_mps: float
    g: float
    aoa_deg: float
    sideslip_deg: float
    throttle: float
    afterburner: bool
    fuel_kg: NotNegative
    fuel_flow_kgps: NotNegative
    target: TargetView
    waypoint: Annotated[int, Field(ge=0)]
    surfaces: Surfaces | None
    input_seq: Annotated[int, Field(ge=0)] | None


class PlayerSnapshot(Message):
    """The whole world, as far as the player's own instruments show it."""

    type: Literal["player_state"]
    version: Literal[1]
    seq: Annotated[int, Field(ge=0)]
    sim_time_s: NotNegative
    own: PlayerAircraft
    contacts: tuple[Contact, ...]


class PlayerEvent(Message):
    type: Literal["event"]
    sim_time_s: NotNegative
    name: EventName
    waypoint: Annotated[int, Field(ge=0)] | None = None

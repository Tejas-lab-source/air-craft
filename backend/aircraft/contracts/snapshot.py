"""The state of a run at one moment, as a spectator sees it (section 8.3)."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Heading, Latitude, Longitude, Message

NotNegative = Annotated[float, Field(ge=0)]


class Contact(Message):
    """What a radar believes about another aircraft. Never its true position."""

    id: str
    source: Literal["own", "carrier"]
    lat: Latitude
    lon: Longitude
    alt_m: float
    age_s: NotNegative
    error_m: NotNegative


class TargetView(Message):
    alt_m: float
    heading_deg: Heading
    speed_mps: NotNegative


class Surfaces(Message):
    """Positions of the control surfaces, only for drawing them.

    Positive is what rolls the jet to the right, raises the nose, or turns the nose to the right."""

    aileron_deg: float
    elevator_deg: float
    rudder_deg: float


class AircraftSnapshot(Message):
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
    throttle: Annotated[float, Field(ge=0, le=1)]
    afterburner: bool
    fuel_kg: NotNegative
    fuel_flow_kgps: NotNegative
    mass_kg: NotNegative
    target: TargetView
    waypoint: Annotated[int, Field(ge=0)]
    contacts: tuple[Contact, ...]
    surfaces: Surfaces | None = None
    """None in recordings that were made before this field existed."""
    input_seq: Annotated[int, Field(ge=0)] | None = None
    """The number of the newest command that this jet follows, when a person flies it."""


class Snapshot(Message):
    type: Literal["state"]
    version: Literal[1]
    seq: Annotated[int, Field(ge=0)]
    sim_time_s: NotNegative
    aircraft: tuple[AircraftSnapshot, ...]

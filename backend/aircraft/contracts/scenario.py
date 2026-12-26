"""A scenario: everything needed to start a run except the pilots (section 8.1).

These models check the shape: names, types, and values that never make sense. The rules about
flying, such as fuel limits and map edges, are in scenarios/validator.py, so that one check can
report all broken rules together.
"""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Heading, Latitude, Longitude, Message


class Position(Message):
    lat: Latitude
    lon: Longitude


class MapArea(Message):
    center: Position
    width_km: Annotated[float, Field(gt=0)]
    height_km: Annotated[float, Field(gt=0)]


class Environment(Message):
    wind_mps: Annotated[float, Field(ge=0)]
    wind_from_deg: Heading
    """Where the wind comes from: 270 blows from west to east."""


class Start(Position):
    alt_m: float
    heading_deg: Heading
    speed_mps: float
    """Through the air, not over the ground."""


class Radar(Message):
    range_km: float
    fov_deg: float
    jammed: bool


class ScenarioAircraft(Message):
    id: AircraftId
    label: str
    model: Literal["f16"]
    start: Start
    fuel_kg: float
    radar: Radar


class Carrier(Position):
    id: str
    label: str
    supports: str
    radar_km: Annotated[float, Field(gt=0)] | None
    """None means no limit."""
    datalink_km: Annotated[float, Field(gt=0)] | None


class Waypoint(Position):
    alt_m: Annotated[float, Field(ge=0)]


class WaypointRace(Message):
    type: Literal["waypoint_race"]
    capture_radius_m: Annotated[float, Field(gt=0)]
    courses: dict[str, tuple[Waypoint, ...]]


class Scenario(Message):
    version: Literal[1]
    name: str
    map: MapArea
    environment: Environment
    time_limit_s: Annotated[float, Field(gt=0)]
    aircraft: Annotated[tuple[ScenarioAircraft, ...], Field(min_length=1, max_length=2)]
    carriers: tuple[Carrier, ...]
    task: WaypointRace

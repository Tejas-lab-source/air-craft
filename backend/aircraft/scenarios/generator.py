"""Random but valid scenarios for training. The same seed always gives the same scenario.

Each one has a single jet, because the first training stages fly alone.
"""

import random
from pathlib import Path

from aircraft.contracts.base import Message
from aircraft.contracts.scenario import (
    Environment,
    MapArea,
    Position,
    Radar,
    Scenario,
    ScenarioAircraft,
    Start,
    Waypoint,
    WaypointRace,
)
from aircraft.simulation.geo import LatLon, LocalPosition, destination, from_local, wrap_360

CONFIG_FILE = Path(__file__).parents[3] / "config" / "generator.v1.json"
MAP = MapArea(center=Position(lat=15.0, lon=88.0), width_km=400, height_km=300)

Range = tuple[float, float]


class GeneratorConfig(Message):
    """Ranges to choose from. They are start values and are expected to be tuned."""

    version: int
    alt_m: Range
    speed_mps: Range
    fuel_kg: Range
    wind_mps: Range
    leg_km: Range
    turn_max_deg: float
    climb_per_leg_max_m: float
    waypoints: int
    start_from_centre_max_km: float


def load_generator_config(path: Path = CONFIG_FILE) -> GeneratorConfig:
    return GeneratorConfig.model_validate_json(path.read_text(encoding="utf-8"))


def generate_scenario(seed: int, config: GeneratorConfig) -> Scenario:
    """Make the scenario that belongs to this seed."""
    rng = random.Random(seed)  # its own generator, so nothing else can change the result
    # Rounding keeps the files readable, and hides tiny differences between computers.
    offset_m = config.start_from_centre_max_km * 1000
    offset = LocalPosition(rng.uniform(-offset_m, offset_m), rng.uniform(-offset_m, offset_m))
    place = _rounded(from_local(LatLon(MAP.center.lat, MAP.center.lon), offset))
    start = Start(
        lat=place.lat,
        lon=place.lon,
        alt_m=round(rng.uniform(*config.alt_m)),
        heading_deg=round(rng.uniform(0, 359.9), 1),
        speed_mps=round(rng.uniform(*config.speed_mps), 1),
    )
    fuel_kg = round(rng.uniform(*config.fuel_kg))
    environment = Environment(
        wind_mps=round(rng.uniform(*config.wind_mps), 1),
        wind_from_deg=round(rng.uniform(0, 359.9), 1),
    )

    course = []
    direction, alt_m = start.heading_deg, start.alt_m
    lowest, highest = config.alt_m
    for _ in range(config.waypoints):
        direction = wrap_360(direction + rng.uniform(-config.turn_max_deg, config.turn_max_deg))
        place = _rounded(destination(place, direction, rng.uniform(*config.leg_km) * 1000))
        change = rng.uniform(-config.climb_per_leg_max_m, config.climb_per_leg_max_m)
        alt_m = round(max(lowest, min(highest, alt_m + change)))
        course.append(Waypoint(lat=place.lat, lon=place.lon, alt_m=alt_m))

    return Scenario(
        version=1,
        name=f"Generated scenario {seed}",
        map=MAP,
        environment=environment,
        time_limit_s=1200,
        aircraft=(
            ScenarioAircraft(
                id="A",
                label="Aircraft A",
                model="f16",
                start=start,
                fuel_kg=fuel_kg,
                radar=Radar(range_km=80, fov_deg=120, jammed=False),
            ),
        ),
        carriers=(),
        task=WaypointRace(
            type="waypoint_race", capture_radius_m=1000, courses={"A": tuple(course)}
        ),
    )


def _rounded(place: LatLon) -> LatLon:
    return LatLon(round(place.lat, 6), round(place.lon, 6))

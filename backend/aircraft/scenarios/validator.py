"""The rules a scenario must follow (PROJECT.md sections 8.1 and 11).

Errors stop a scenario from being used. Warnings do not. All problems are reported together, each
with the exact field that caused it.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from aircraft.contracts.scenario import Position, Scenario, ScenarioAircraft
from aircraft.simulation.geo import LatLon, distance_m, from_local, to_local
from aircraft.simulation.geo import LocalPosition as Local
from aircraft.simulation.jsbsim_engine import MAX_FUEL_KG, EngineError
from aircraft.simulation.world import start_engine

START_ALT_M = (1000, 12_000)
START_SPEED_MPS = (150, 350)
MIN_START_DISTANCE_M = 5000
MIN_WAYPOINT_DISTANCE_M = 8000

SAFE_TURNS_FILE = Path(__file__).parents[3] / "config" / "safe_turns.f16.json"


@dataclass(frozen=True, slots=True)
class SafeRow:
    """The speeds at which the jet turns safely at one height."""

    alt_m: float
    speeds_mps: list[tuple[float, float]]


@dataclass(frozen=True, slots=True)
class Problem:
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class Report:
    errors: tuple[Problem, ...]
    warnings: tuple[Problem, ...]


def validate(scenario: Scenario) -> Report:
    """Check every rule."""
    errors = [
        *_outside_map(scenario),
        *_aircraft_errors(scenario),
        *_carrier_errors(scenario),
        *_course_errors(scenario),
    ]
    warnings = [
        *_carrier_warnings(scenario),
        *_short_legs(scenario),
        *_unsafe_turns(scenario),
    ]
    return Report(tuple(errors), tuple(warnings))


def _points(scenario: Scenario) -> Iterator[tuple[str, Position]]:
    for i, aircraft in enumerate(scenario.aircraft):
        yield f"aircraft[{i}].start", aircraft.start
    for i, carrier in enumerate(scenario.carriers):
        yield f"carriers[{i}]", carrier
    for aircraft_id, course in scenario.task.courses.items():
        for i, waypoint in enumerate(course):
            yield f"task.courses.{aircraft_id}[{i}]", waypoint


def _outside_map(scenario: Scenario) -> Iterator[Problem]:
    area = scenario.map
    for field, point in _points(scenario):
        try:
            local = to_local(_latlon(area.center), _latlon(point))
        except ValueError:  # on the other side of the Earth
            yield Problem(field, "Must be inside the map")
            continue
        if abs(local.north_m) > area.height_km * 500:
            yield Problem(
                f"{field}.lat",
                f"Must be inside the map: {abs(local.north_m) / 1000:.1f} km north or south of "
                f"the centre, the limit is {area.height_km / 2:g} km",
            )
        if abs(local.east_m) > area.width_km * 500:
            yield Problem(
                f"{field}.lon",
                f"Must be inside the map: {abs(local.east_m) / 1000:.1f} km east or west of "
                f"the centre, the limit is {area.width_km / 2:g} km",
            )


def _aircraft_errors(scenario: Scenario) -> Iterator[Problem]:
    seen: list[ScenarioAircraft] = []
    for i, aircraft in enumerate(scenario.aircraft):
        field = f"aircraft[{i}]"
        if any(other.id == aircraft.id for other in seen):
            yield Problem(f"{field}.id", f"Two aircraft have the id {aircraft.id}")

        can_try_to_trim = True
        if not 0 < aircraft.fuel_kg <= MAX_FUEL_KG:
            can_try_to_trim = False
            yield Problem(
                f"{field}.fuel_kg", f"Fuel must be more than 0 and at most {MAX_FUEL_KG:.0f} kg"
            )
        for name, value, (low, high), unit in (
            ("alt_m", aircraft.start.alt_m, START_ALT_M, "m"),
            ("speed_mps", aircraft.start.speed_mps, START_SPEED_MPS, "m/s"),
        ):
            if not low <= value <= high:
                can_try_to_trim = False
                yield Problem(f"{field}.start.{name}", f"Must be from {low} to {high} {unit}")
        if can_try_to_trim:
            yield from _trim_errors(scenario, aircraft, field)

        if aircraft.radar.range_km <= 0:
            yield Problem(f"{field}.radar.range_km", "Radar range must be more than 0 km")
        if not 1 <= aircraft.radar.fov_deg <= 360:
            yield Problem(f"{field}.radar.fov_deg", "Field of view must be from 1 to 360 degrees")

        for other in seen:
            distance = _distance_m(aircraft.start, other.start)
            if distance < MIN_START_DISTANCE_M:
                yield Problem(
                    f"{field}.start",
                    f"Must start at least {MIN_START_DISTANCE_M / 1000:g} km from aircraft "
                    f"{other.id}, the distance is {distance / 1000:.1f} km",
                )
        seen.append(aircraft)


def _trim_errors(scenario: Scenario, aircraft: ScenarioAircraft, field: str) -> Iterator[Problem]:
    try:
        start_engine(aircraft, scenario.environment)
    except EngineError:
        start = aircraft.start
        yield Problem(
            f"{field}.start",
            f"JSBSim finds no level flight for aircraft {aircraft.id} at {start.alt_m:g} m and "
            f"{start.speed_mps:g} m/s with {aircraft.fuel_kg:g} kg of fuel. Change one of them",
        )


def _carrier_errors(scenario: Scenario) -> Iterator[Problem]:
    aircraft_ids = {aircraft.id for aircraft in scenario.aircraft}
    supported: set[str] = set()
    carrier_ids: set[str] = set()
    for i, carrier in enumerate(scenario.carriers):
        if carrier.id in carrier_ids:
            yield Problem(f"carriers[{i}].id", f"Two carriers have the id {carrier.id}")
        if carrier.supports not in aircraft_ids:
            yield Problem(f"carriers[{i}].supports", f"There is no aircraft {carrier.supports!r}")
        elif carrier.supports in supported:
            yield Problem(
                f"carriers[{i}].supports", f"Aircraft {carrier.supports} already has a carrier"
            )
        carrier_ids.add(carrier.id)
        supported.add(carrier.supports)


def _course_errors(scenario: Scenario) -> Iterator[Problem]:
    courses = scenario.task.courses
    aircraft_ids = {aircraft.id for aircraft in scenario.aircraft}
    for aircraft_id in sorted(aircraft_ids):
        if not courses.get(aircraft_id):
            yield Problem(
                f"task.courses.{aircraft_id}",
                f"Aircraft {aircraft_id} needs a course with at least one waypoint",
            )
    for name in courses:
        if name not in aircraft_ids:
            yield Problem(f"task.courses.{name}", f"There is no aircraft {name!r}")


def _carrier_warnings(scenario: Scenario) -> Iterator[Problem]:
    area = scenario.map
    corners = [
        from_local(_latlon(area.center), Local(east * area.width_km, north * area.height_km))
        for east in (-500, 500)
        for north in (-500, 500)
    ]
    for i, carrier in enumerate(scenario.carriers):
        if carrier.radar_km is None:
            continue
        farthest_km = max(distance_m(_latlon(carrier), corner) for corner in corners) / 1000
        if carrier.radar_km >= farthest_km:
            yield Problem(
                f"carriers[{i}].radar_km",
                f"Coverage reaches past the whole map ({farthest_km:.0f} km is enough), "
                "so the limit has no effect",
            )


def _short_legs(scenario: Scenario) -> Iterator[Problem]:
    for aircraft_id, course in scenario.task.courses.items():
        for i in range(1, len(course)):
            distance = _distance_m(course[i - 1], course[i])
            if distance < MIN_WAYPOINT_DISTANCE_M:
                yield Problem(
                    f"task.courses.{aircraft_id}[{i}]",
                    f"Only {distance / 1000:.1f} km from the waypoint before it. Less than "
                    f"{MIN_WAYPOINT_DISTANCE_M / 1000:g} km is tighter than the jet can turn "
                    "comfortably",
                )


def _unsafe_turns(scenario: Scenario) -> Iterator[Problem]:
    """A waypoint has no speed of its own, so its height is checked at the start speed."""
    rows = [SafeRow(**row) for row in json.loads(SAFE_TURNS_FILE.read_text("utf-8"))["rows"]]
    for i, aircraft in enumerate(scenario.aircraft):
        speed = aircraft.start.speed_mps
        places = [(f"aircraft[{i}].start", aircraft.start.alt_m)]
        for j, waypoint in enumerate(scenario.task.courses.get(aircraft.id, ())):
            places.append((f"task.courses.{aircraft.id}[{j}].alt_m", waypoint.alt_m))
        for field, alt in places:
            if not _is_safe(rows, alt, speed):
                yield Problem(
                    field,
                    f"{alt:g} m at {speed:g} m/s is outside the safe range for turns: the jet may "
                    "move more than 20 m from its height",
                )


def _is_safe(rows: list[SafeRow], alt_m: float, speed_mps: float) -> bool:
    """Between two heights in the table, the speed must be safe at both."""
    below = [row for row in rows if row.alt_m <= alt_m]
    above = [row for row in rows if row.alt_m >= alt_m]
    if not below or not above:
        return False
    return all(
        any(low <= speed_mps <= high for low, high in row.speeds_mps)
        for row in (below[-1], above[0])
    )


def _latlon(point: Position) -> LatLon:
    return LatLon(point.lat, point.lon)


def _distance_m(a: Position, b: Position) -> float:
    return distance_m(_latlon(a), _latlon(b))

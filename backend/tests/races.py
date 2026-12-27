"""Small races that the tests share."""

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event
from aircraft.contracts.scenario import Environment, MapArea, Position, Scenario, Start, Waypoint
from aircraft.contracts.snapshot import Snapshot
from aircraft.control.flight_controller import Target
from aircraft.pilots.base import Observation, Pilot
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.scenarios.loader import load_preset
from aircraft.simulation.geo import LatLon, destination
from aircraft.simulation.runner import Simulation

CENTRE = LatLon(15.0, 88.0)
PRESET = load_preset("preset_1").scenario


def rules() -> RulesPilot:
    return RulesPilot(load_rules_config())


class HoldPilot:
    """Ignores the course and everything else, and flies straight on at its first height."""

    def reset(self, seed: int) -> None:
        self._target: Target | None = None

    def decide(self, observation: Observation) -> Target:
        own = observation.own
        self._target = self._target or Target(own.alt_m, own.heading_deg, own.speed_mps)
        return self._target


def at(bearing: float, km: float, start: LatLon = CENTRE) -> LatLon:
    return destination(start, bearing, km * 1000)


def start(where: LatLon, heading: float, alt_m: float = 7000, speed_mps: float = 250) -> Start:
    return Start(
        lat=where.lat, lon=where.lon, alt_m=alt_m, heading_deg=heading, speed_mps=speed_mps
    )


def waypoint(where: LatLon, alt_m: float = 7000) -> Waypoint:
    return Waypoint(lat=where.lat, lon=where.lon, alt_m=alt_m)


def race(
    starts: list[Start],
    courses: list[list[Waypoint]],
    *,
    fuel_kg: float = 3000,
    time_limit_s: float = 1200,
    map_km: float = 400,
    wind: tuple[float, float] = (0, 0),
) -> Scenario:
    """One or two jets with their own courses, without a carrier."""
    jets = tuple(
        jet.model_copy(update={"start": place, "fuel_kg": fuel_kg})
        for jet, place in zip(PRESET.aircraft, starts, strict=False)
    )
    task = PRESET.task.model_copy(
        update={
            "courses": {jet.id: tuple(course) for jet, course in zip(jets, courses, strict=True)}
        }
    )
    centre = Position(lat=CENTRE.lat, lon=CENTRE.lon)
    return PRESET.model_copy(
        update={
            "aircraft": jets,
            "task": task,
            "time_limit_s": time_limit_s,
            "map": MapArea(center=centre, width_km=map_km, height_km=map_km),
            "environment": Environment(wind_mps=wind[0], wind_from_deg=wind[1]),
        }
    )


def head_on() -> Scenario:
    """Two jets at the same height, 30 km apart, flying straight at each other."""
    return race(
        [start(at(270, 15), 90), start(at(90, 15), 270)],
        [[waypoint(at(90, 40))], [waypoint(at(270, 40))]],
    )


def fly(
    scenario: Scenario, pilot: type[HoldPilot] | None = None, seed: int = 1
) -> tuple[Simulation, list[Snapshot | Event]]:
    """Fly to the end with rules pilots, or with another kind of pilot."""
    pilots: dict[AircraftId, Pilot] = {
        jet.id: pilot() if pilot else rules() for jet in scenario.aircraft
    }
    simulation = Simulation(scenario, pilots, seed)
    return simulation, list(simulation.messages())


def names(messages: list[Snapshot | Event]) -> list[tuple[str, str | None]]:
    return [(m.name, m.aircraft) for m in messages if isinstance(m, Event)]

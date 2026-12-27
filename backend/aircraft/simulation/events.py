"""The referee: follows each course, notices events, adds up fuel, and decides when a run ends.

It works on the true world state, so nothing in here may be given to a pilot except the goal,
which contains only the pilot's own course.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Message
from aircraft.contracts.events import Event, EventName
from aircraft.contracts.recording import AircraftResult, EndReason, Leg, RunResult
from aircraft.contracts.scenario import Scenario, Waypoint
from aircraft.control.flight_controller import Target
from aircraft.rl.observation import Goal, hold_goal
from aircraft.sensors.carrier import carrier_linked
from aircraft.simulation.geo import LatLon, bearing_deg, distance_m, shortest_turn, to_local
from aircraft.simulation.jsbsim_engine import DEFAULT_DT_S, AircraftState

CONFIG_FILE = Path(__file__).parents[3] / "config" / "events.v1.json"
FASTEST_MPS = 1000  # over the ground; no F-16 with any allowed wind comes near this
SLOW_CHECK_STEPS = 12  # map edge and data link change slowly: 10 checks a second are enough

Positive = Annotated[float, Field(gt=0)]


class EventConfig(Message):
    version: Literal[1]
    too_close_m: Positive
    collision_m: Positive
    fuel_low_kg: Positive
    max_g: Positive
    max_aoa_deg: Positive


def load_event_config(path: Path = CONFIG_FILE) -> EventConfig:
    return EventConfig.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(slots=True)
class _Progress:
    """How far one jet is on its course."""

    course: tuple[Waypoint, ...]
    speed_mps: float
    fuel_kg: float  # at the last step
    next_waypoint: int = 0
    leg_start_s: float = 0.0
    leg_fuel_kg: float = 0.0
    legs: list[Leg] = field(default_factory=list)
    look_again_s: float = 0.0
    finish_s: float | None = None
    own_contact_steps: int = 0
    carrier_contact_steps: int = 0
    active: set[EventName] = field(default_factory=set)
    """Conditions that are true now, so that each is reported only when it begins."""


class Referee:
    """Call `check` after every world step."""

    def __init__(
        self,
        scenario: Scenario,
        states: Mapping[AircraftId, AircraftState],
        config: EventConfig,
        hold: Target | None = None,
    ) -> None:
        """With `hold`, the jets hold that target and their waypoints do not count."""
        self._hold = hold
        self._scenario = scenario
        self._config = config
        self._jets = {
            jet.id: _Progress(
                scenario.task.courses[jet.id], jet.start.speed_mps, states[jet.id].fuel_kg
            )
            for jet in scenario.aircraft
        }
        self._closest_m = math.inf
        self._are_too_close = False
        self._time_s = 0.0
        self.end_reason: EndReason | None = None
        self._failed: set[AircraftId] = set()

    def has_finished(self, aircraft_id: AircraftId) -> bool:
        return self._jets[aircraft_id].finish_s is not None

    def start_speed_mps(self, aircraft_id: AircraftId) -> float:
        """The speed the course is flown at."""
        return self._jets[aircraft_id].speed_mps

    def finished_legs(self, aircraft_id: AircraftId) -> tuple[Leg, ...]:
        return tuple(self._jets[aircraft_id].legs)

    def next_waypoint(self, aircraft_id: AircraftId) -> int:
        """Index of the waypoint to reach next. After the course, the number of waypoints."""
        return self._jets[aircraft_id].next_waypoint

    def goal(self, aircraft_id: AircraftId, own: AircraftState) -> Goal:
        """The way to the next waypoint, from where the jet is now."""
        if self._hold is not None:
            return hold_goal(self._hold)
        jet = self._jets[aircraft_id]
        # After the course is finished, the last waypoint stays the goal.
        index = min(jet.next_waypoint, len(jet.course) - 1)
        waypoint = jet.course[index]
        here, there = LatLon(own.lat, own.lon), LatLon(waypoint.lat, waypoint.lon)
        direction = bearing_deg(here, there)
        turn = 0.0
        if index + 1 < len(jet.course):
            after = jet.course[index + 1]
            turn = shortest_turn(direction, bearing_deg(there, LatLon(after.lat, after.lon)))
        return Goal(
            direction_deg=direction,
            distance_m=_distance_m(own, waypoint),
            alt_m=waypoint.alt_m,
            speed_mps=jet.speed_mps,
            waypoints_left=1 - jet.next_waypoint / len(jet.course),
            next_turn_deg=turn,
        )

    def distance_to_waypoint_m(
        self, aircraft_id: AircraftId, index: int, own: AircraftState
    ) -> float:
        return _distance_m(own, self._jets[aircraft_id].course[index])

    def is_true_now(self, aircraft_id: AircraftId, name: EventName) -> bool:
        """Whether a condition that is reported as an event is still true."""
        return name in self._jets[aircraft_id].active

    @property
    def are_too_close(self) -> bool:
        return self._are_too_close

    def check(
        self,
        step: int,
        states: Mapping[AircraftId, AircraftState],
        contacts: Mapping[AircraftId, tuple[bool, bool]],
    ) -> list[Event]:
        """Look at the world after a step. `contacts` says who has an own and a carrier contact."""
        self._time_s = step * DEFAULT_DT_S
        events: list[Event] = []
        for aircraft_id, state in states.items():
            self._add_fuel(aircraft_id, state)
            events += self._check_waypoint(aircraft_id, state)
            events += self._check_conditions(aircraft_id, state, contacts[aircraft_id])
        if step % SLOW_CHECK_STEPS == 0:
            events += self._check_map_and_link(states)
        events += self._check_distance(states)
        events += self._check_end(states, events)
        return events

    def stop(self, reason: EndReason) -> Event:
        """End the run now. Also used by the runner when the simulation itself fails."""
        self.end_reason = reason
        return self._event("run_ended")

    def result(self) -> RunResult:
        if self.end_reason is None:
            raise RuntimeError("The run has not ended yet")
        return RunResult(
            type="result",
            version=1,
            reason=self.end_reason,
            winner=self._winner(),
            sim_time_s=self._time_s,
            closest_distance_m=None if self._closest_m == math.inf else self._closest_m,
            aircraft=tuple(self._aircraft_result(aircraft_id) for aircraft_id in self._jets),
        )

    def _add_fuel(self, aircraft_id: AircraftId, state: AircraftState) -> None:
        jet = self._jets[aircraft_id]
        if jet.finish_s is None:
            jet.leg_fuel_kg += jet.fuel_kg - state.fuel_kg
        jet.fuel_kg = state.fuel_kg

    def _check_waypoint(self, aircraft_id: AircraftId, state: AircraftState) -> list[Event]:
        jet = self._jets[aircraft_id]
        if jet.finish_s is not None or self._hold is not None or self._time_s < jet.look_again_s:
            return []
        distance = _distance_m(state, jet.course[jet.next_waypoint])
        missing = distance - self._scenario.task.capture_radius_m
        if missing > 0:
            # Even the fastest jet needs this long, so looking earlier would only cost time.
            jet.look_again_s = self._time_s + missing / FASTEST_MPS
            return []

        events = [self._event("waypoint_reached", aircraft_id, jet.next_waypoint)]
        jet.legs.append(self._leg(jet, reached=True))
        jet.next_waypoint += 1
        jet.leg_start_s = self._time_s
        jet.leg_fuel_kg = 0.0
        if jet.next_waypoint == len(jet.course):
            jet.finish_s = self._time_s
            events.append(self._event("course_finished", aircraft_id))
        return events

    def _check_conditions(
        self, aircraft_id: AircraftId, state: AircraftState, contacts: tuple[bool, bool]
    ) -> list[Event]:
        jet, config = self._jets[aircraft_id], self._config
        has_own, has_carrier = contacts
        jet.own_contact_steps += has_own
        jet.carrier_contact_steps += has_carrier
        exceeded = state.g > config.max_g or state.aoa_deg > config.max_aoa_deg
        return [
            *self._begins(aircraft_id, "contact_found", has_own or has_carrier, "contact_lost"),
            *self._begins(aircraft_id, "fuel_low", state.fuel_kg < config.fuel_low_kg),
            *self._begins(aircraft_id, "fuel_empty", state.fuel_kg <= 0),
            *self._begins(aircraft_id, "limit_exceeded", exceeded),
            *self._begins(aircraft_id, "crashed", state.alt_m <= 0),
        ]

    def _check_map_and_link(self, states: Mapping[AircraftId, AircraftState]) -> list[Event]:
        events = []
        area = self._scenario.map
        for aircraft_id, state in states.items():
            local = to_local(LatLon(area.center.lat, area.center.lon), LatLon(state.lat, state.lon))
            outside = (
                abs(local.east_m) > area.width_km * 500 or abs(local.north_m) > area.height_km * 500
            )
            events += self._begins(aircraft_id, "left_map", outside)
            for carrier in self._scenario.carriers:
                if carrier.supports == aircraft_id:
                    unlinked = not carrier_linked(carrier, state)
                    events += self._begins(
                        aircraft_id, "carrier_link_lost", unlinked, "carrier_link_restored"
                    )
        return events

    def _check_distance(self, states: Mapping[AircraftId, AircraftState]) -> list[Event]:
        if len(states) < 2:
            return []
        a, b = states.values()
        surface = distance_m(LatLon(a.lat, a.lon), LatLon(b.lat, b.lon))
        distance = math.hypot(surface, a.alt_m - b.alt_m)
        self._closest_m = min(self._closest_m, distance)

        events = []
        too_close = distance < self._config.too_close_m
        if too_close and not self._are_too_close:
            events.append(self._event("too_close"))
        self._are_too_close = too_close
        if distance < self._config.collision_m:
            self._failed |= states.keys()
            events += [self._event("crashed", aircraft_id) for aircraft_id in states]
            events.append(self.stop("collision"))
        return events

    def _check_end(
        self, states: Mapping[AircraftId, AircraftState], events: list[Event]
    ) -> list[Event]:
        if self.end_reason is not None:
            return []
        # A finished jet only waits for the other one, so its problems no longer count.
        reasons: tuple[EndReason, ...] = ("crashed", "left_map", "fuel_empty")
        for reason in reasons:
            failed = {
                event.aircraft
                for event in events
                if event.name == reason
                and event.aircraft is not None
                and not self.has_finished(event.aircraft)
            }
            if failed:
                self._failed |= failed
                return [self.stop(reason)]
        if all(self.has_finished(aircraft_id) for aircraft_id in states):
            return [self.stop("all_finished")]
        if self._time_s >= self._scenario.time_limit_s:
            return [self.stop("time_limit")]
        return []

    def _winner(self) -> AircraftId | None:
        """First to finish. If nobody finished, a jet wins when only the other one failed."""
        if len(self._jets) < 2:
            return None
        times = {name: jet.finish_s for name, jet in self._jets.items() if jet.finish_s is not None}
        if times:
            first = min(times.values())
            winners = [name for name, time in times.items() if time == first]
        else:
            winners = [name for name in self._jets if self._failed and name not in self._failed]
        return winners[0] if len(winners) == 1 else None

    def _aircraft_result(self, aircraft_id: AircraftId) -> AircraftResult:
        jet = self._jets[aircraft_id]
        legs = list(jet.legs)
        if jet.finish_s is None:
            legs.append(self._leg(jet, reached=False))
        return AircraftResult(
            id=aircraft_id,
            finished=jet.finish_s is not None,
            waypoints_reached=jet.next_waypoint,
            waypoints_total=len(jet.course),
            time_s=self._time_s if jet.finish_s is None else jet.finish_s,
            fuel_used_kg=sum(leg.fuel_kg for leg in legs),
            legs=tuple(legs),
            own_contact_s=jet.own_contact_steps * DEFAULT_DT_S,
            carrier_contact_s=jet.carrier_contact_steps * DEFAULT_DT_S,
        )

    def _leg(self, jet: _Progress, reached: bool) -> Leg:
        return Leg(
            waypoint=jet.next_waypoint,
            reached=reached,
            time_s=self._time_s - jet.leg_start_s,
            fuel_kg=jet.leg_fuel_kg,
        )

    def _begins(
        self,
        aircraft_id: AircraftId,
        name: EventName,
        is_true: bool,
        name_at_end: EventName | None = None,
    ) -> list[Event]:
        """An event when a condition starts, and another when it stops if that has a name."""
        active = self._jets[aircraft_id].active
        if is_true and name not in active:
            active.add(name)
            return [self._event(name, aircraft_id)]
        if not is_true and name in active:
            active.remove(name)
            return [self._event(name_at_end, aircraft_id)] if name_at_end else []
        return []

    def _event(
        self, name: EventName, aircraft_id: AircraftId | None = None, waypoint: int | None = None
    ) -> Event:
        return Event(
            type="event",
            sim_time_s=self._time_s,
            name=name,
            aircraft=aircraft_id,
            waypoint=waypoint,
        )


def _distance_m(own: AircraftState, waypoint: Waypoint) -> float:
    """In 3D: along the surface and in height."""
    surface = distance_m(LatLon(own.lat, own.lon), LatLon(waypoint.lat, waypoint.lon))
    return math.hypot(surface, waypoint.alt_m - own.alt_m)

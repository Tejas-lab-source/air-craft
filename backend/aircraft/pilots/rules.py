"""The rule-based pilot: simple if/else flying, and the baseline that a trained model must beat."""

import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message
from aircraft.contracts.snapshot import Contact
from aircraft.control.flight_controller import Target
from aircraft.pilots.base import Observation
from aircraft.simulation.geo import LatLon, bearing_deg, distance_m, shortest_turn

CONFIG_FILE = Path(__file__).parents[3] / "config" / "rules_pilot.v1.json"
TUNED_FILE = CONFIG_FILE.with_name("rules_pilot.tuned.v1.json")
GRAVITY_MPS2 = 9.81

Positive = Annotated[float, Field(gt=0)]


class RulesConfig(Message):
    version: Literal[1]
    contact_close_m: Positive
    """Change height when a contact is closer than this."""
    contact_clear_m: Positive
    """Go back to the course when it is farther than this."""
    height_change_m: Positive
    turn_bank_deg: Annotated[float, Field(gt=0, lt=90)]
    """Bank used to estimate the turning circle. Less than the real 60, to be careful."""
    turn_room_factor: Annotated[float, Field(ge=1)]
    extra_room_per_miss: Positive
    speed_mps: Positive | None = None
    """Fly at this speed. None means the goal speed, which is only a hint."""


def load_rules_config(path: Path = CONFIG_FILE) -> RulesConfig:
    return RulesConfig.model_validate_json(path.read_text(encoding="utf-8"))


class RulesPilot:
    """Flies towards the next waypoint, keeps clear of contacts, and turns back after a miss."""

    def __init__(self, config: RulesConfig) -> None:
        self._config = config
        self.reset(0)

    def reset(self, seed: int) -> None:
        """The rules use no random numbers, so the seed changes nothing."""
        self._avoid_alt_m: float | None = None
        self._waypoints_left = math.inf
        self._misses = 0
        self._making_room_heading: float | None = None

    def decide(self, observation: Observation) -> Target:
        goal = observation.goal
        return Target(
            alt_m=self._height(observation),
            heading_deg=self._heading(observation),
            speed_mps=self._config.speed_mps or goal.speed_mps,
        )

    def _heading(self, observation: Observation) -> float:
        """Straight to the waypoint, unless it lies inside the turning circle.

        Turning towards such a waypoint would only circle around it for ever. The pilot flies
        straight on until there is room to turn back, and takes more room after every miss.
        """
        own, goal, config = observation.own, observation.goal, self._config
        if goal.waypoints_left != self._waypoints_left:  # a new waypoint: start afresh
            self._waypoints_left = goal.waypoints_left
            self._misses = 0
            self._making_room_heading = None

        radius = own.speed_mps**2 / (GRAVITY_MPS2 * math.tan(math.radians(config.turn_bank_deg)))
        height = goal.alt_m - own.alt_m
        surface = math.sqrt(max(0.0, goal.distance_m**2 - height**2))
        off_nose = math.radians(shortest_turn(own.heading_deg, goal.direction_deg))
        ahead, aside = surface * math.cos(off_nose), abs(surface * math.sin(off_nose))
        from_circle_centre = math.hypot(ahead, aside - radius)

        if self._making_room_heading is None:
            if from_circle_centre < radius:
                self._misses += 1
                self._making_room_heading = own.heading_deg
        else:
            room = config.turn_room_factor + config.extra_room_per_miss * (self._misses - 1)
            if from_circle_centre > radius * room:
                self._making_room_heading = None

        if self._making_room_heading is not None:
            return self._making_room_heading
        return goal.direction_deg

    def _height(self, observation: Observation) -> float:
        """The height of the waypoint, or a height that keeps clear of a close contact."""
        own, config = observation.own, self._config
        tracks = observation.tracks
        track = tracks.own or tracks.carrier  # own radar is more precise
        if track is None:
            self._avoid_alt_m = None
            return observation.goal.alt_m

        contact = track.contact
        distance = math.hypot(
            distance_m(LatLon(own.lat, own.lon), LatLon(contact.lat, contact.lon)),
            contact.alt_m - own.alt_m,
        )
        if self._avoid_alt_m is None and distance < config.contact_close_m:
            change = config.height_change_m
            self._avoid_alt_m = own.alt_m + (
                change if self._goes_up(observation, contact) else -change
            )
        elif distance > config.contact_clear_m:
            self._avoid_alt_m = None
        return observation.goal.alt_m if self._avoid_alt_m is None else self._avoid_alt_m

    @staticmethod
    def _goes_up(observation: Observation, contact: Contact) -> bool:
        """Away from the contact if its height is clearly different, else by its direction.

        The compass direction from one jet to the other is always opposite for the two jets. So if
        both use "contact in the east: go up", one climbs and the other descends.
        """
        own = observation.own
        difference = own.alt_m - contact.alt_m
        if abs(difference) > 2 * contact.error_m:
            return difference > 0
        return bearing_deg(LatLon(own.lat, own.lon), LatLon(contact.lat, contact.lon)) < 180

"""The 42 numbers a pilot sees, version 1 (PROJECT.md section 13.2).

Every value is scaled and clipped to -1 to 1. Directions are relative to the nose, so a skill
learned in one part of the map works everywhere. The other jet appears only through contacts: its
true state is not an input, so it cannot leak in.
"""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from aircraft.contracts.scenario import MapArea
from aircraft.control.flight_controller import Target
from aircraft.sensors.errors import Track
from aircraft.sensors.suite import Tracks
from aircraft.simulation.geo import LatLon, bearing_deg, distance_m, to_local
from aircraft.simulation.jsbsim_engine import MAX_FUEL_KG, AircraftState

OBSERVATION_VERSION = 1
OBSERVATION_SIZE = 42
CONTACT_SIZE = 8

ObservationVector = NDArray[np.float32]
Action = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Goal:
    """Where the pilot should go now. Whoever tracks the task fills this in."""

    direction_deg: float
    """Compass direction to the goal."""
    distance_m: float
    alt_m: float
    speed_mps: float
    waypoints_left: float
    """Share of the course that is left: 1 at the start, 0 at the end."""
    next_turn_deg: float
    """Turn needed at the next waypoint, positive to the right."""


def hold_goal(target: Target) -> Goal:
    """The goal of the hold task: the wanted heading, with distance always at its maximum."""
    return Goal(
        direction_deg=target.heading_deg,
        distance_m=math.inf,
        alt_m=target.alt_m,
        speed_mps=target.speed_mps,
        waypoints_left=0,
        next_turn_deg=0,
    )


def build_observation(
    own: AircraftState, goal: Goal, previous_action: Action, tracks: Tracks, area: MapArea
) -> ObservationVector:
    values = [
        own.alt_m / 10_000,
        own.speed_mps / 300,
        own.climb_mps / 100,
        _sin(own.pitch_deg),
        _sin(own.roll_deg),
        _cos(own.roll_deg),
        own.roll_rate_rps / 2,
        own.pitch_rate_rps,
        own.yaw_rate_rps,
        own.aoa_deg / 25,
        own.sideslip_deg / 10,
        (own.g - 1) / 8,
        own.fuel_kg / MAX_FUEL_KG,
        own.throttle,
        _sin(goal.direction_deg - own.heading_deg),
        _cos(goal.direction_deg - own.heading_deg),
        goal.distance_m / 50_000,
        (goal.alt_m - own.alt_m) / 1000,
        (goal.speed_mps - own.speed_mps) / 50,
        goal.waypoints_left,
        _sin(goal.next_turn_deg),
        _cos(goal.next_turn_deg),
        *previous_action,
        _map_edge_m(own, area) / 50_000,
        *_contact_values(own, tracks.own),
        *_contact_values(own, tracks.carrier),
    ]
    return np.clip(np.array(values, dtype=np.float32), -1, 1)


def _contact_values(own: AircraftState, track: Track | None) -> list[float]:
    if track is None:
        return [0.0] * CONTACT_SIZE
    contact = track.contact
    here, there = LatLon(own.lat, own.lon), LatLon(contact.lat, contact.lon)
    direction = bearing_deg(here, there) - own.heading_deg
    height_m = contact.alt_m - own.alt_m
    return [
        1.0,
        _sin(direction),
        _cos(direction),
        math.hypot(distance_m(here, there), height_m) / 200_000,
        height_m / 5000,
        track.closing_speed_mps / 600,
        contact.age_s / 10,
        contact.error_m / 2000,
    ]


def _map_edge_m(own: AircraftState, area: MapArea) -> float:
    """Distance to the nearest edge. Negative outside the map."""
    local = to_local(LatLon(area.center.lat, area.center.lon), LatLon(own.lat, own.lon))
    return min(area.width_km * 500 - abs(local.east_m), area.height_km * 500 - abs(local.north_m))


def _sin(degrees: float) -> float:
    return math.sin(math.radians(degrees))


def _cos(degrees: float) -> float:
    return math.cos(math.radians(degrees))

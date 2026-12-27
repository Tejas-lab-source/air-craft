"""The points for one decision, part by part (PROJECT.md section 14).

Each function returns a dictionary, and the reward is the sum of its values. All parts are logged,
so a strange score can always be traced to one of them.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message
from aircraft.rl.observation import Action

CONFIG_FOLDER = Path(__file__).parents[3] / "config"
WAYPOINT_FILE = CONFIG_FOLDER / "reward.waypoint.v1.json"
HOLD_FILE = CONFIG_FOLDER / "reward.hold.v2.json"

Positive = Annotated[float, Field(gt=0)]
Penalty = Annotated[float, Field(le=0)]
Parts = dict[str, float]


class WaypointReward(Message):
    version: Literal[1]
    progress_per_km: Positive
    fuel_per_kg: Penalty
    time_per_decision: Penalty
    smoothness: Penalty
    limit: Penalty
    separation: Penalty
    waypoint: Positive
    failure: Penalty


class Closeness(Message):
    """How the points fall with the error: a narrow peak on top of a wide hill."""

    weight: Positive
    narrow: Positive
    wide: Positive

    def points(self, error: float) -> float:
        """The wide hill shows the way from far away, the narrow peak rewards precision."""
        peak = math.exp(-((error / self.narrow) ** 2))
        hill = math.exp(-abs(error) / self.wide)
        return self.weight * (0.5 * peak + 0.5 * hill)


class HoldReward(Message):
    version: Literal[2]
    height: Closeness
    heading: Closeness
    speed: Closeness
    smoothness: Penalty
    limit: Penalty
    failure: Penalty


def load_waypoint_reward(path: Path = WAYPOINT_FILE) -> WaypointReward:
    return WaypointReward.model_validate_json(path.read_text(encoding="utf-8"))


def load_hold_reward(path: Path = HOLD_FILE) -> HoldReward:
    return HoldReward.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class Flown:
    """What happened during one decision, for any task."""

    action: Action
    previous_action: Action
    limit_exceeded: bool
    failed: bool
    """Crash, collision, left the map or no fuel."""


@dataclass(frozen=True, slots=True)
class WaypointFlown(Flown):
    progress_m: float
    """How much closer to the waypoint that was the goal at the start of the decision."""
    fuel_kg: float
    waypoints_reached: int
    too_close: bool


@dataclass(frozen=True, slots=True)
class HoldFlown(Flown):
    alt_error_m: float
    heading_error_deg: float
    speed_error_mps: float


def waypoint_reward(flown: WaypointFlown, config: WaypointReward) -> Parts:
    return {
        "progress": config.progress_per_km * flown.progress_m / 1000,
        "fuel": config.fuel_per_kg * flown.fuel_kg,
        "time": config.time_per_decision,
        "smoothness": config.smoothness * _roughness(flown),
        "limits": config.limit if flown.limit_exceeded else 0.0,
        "separation": config.separation if flown.too_close else 0.0,
        "waypoint": config.waypoint * flown.waypoints_reached,
        "failure": config.failure if flown.failed else 0.0,
    }


def hold_reward(flown: HoldFlown, config: HoldReward) -> Parts:
    return {
        "height": config.height.points(flown.alt_error_m),
        "heading": config.heading.points(flown.heading_error_deg),
        "speed": config.speed.points(flown.speed_error_mps),
        "smoothness": config.smoothness * _roughness(flown),
        "limits": config.limit if flown.limit_exceeded else 0.0,
        "failure": config.failure if flown.failed else 0.0,
    }


def _roughness(flown: Flown) -> float:
    return sum(
        (now - before) ** 2 for now, before in zip(flown.action, flown.previous_action, strict=True)
    )

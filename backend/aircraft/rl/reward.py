"""The points for one decision, part by part (PROJECT.md section 14).

Each function returns a dictionary, and the reward is the sum of its values. All parts are logged,
so a strange score can always be traced to one of them.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message, SafeId
from aircraft.rl.observation import Action
from aircraft.storage.files import DATA_FOLDER, create_only, reward_numbers, reward_path

CONFIG_FOLDER = Path(__file__).parents[3] / "config"
HOLD_FILE = CONFIG_FOLDER / "reward.hold.v2.json"
FIRST_OWN_VERSION = 101
"""Numbers from here on are made on page 4. The project itself will never use them."""

Positive = Annotated[float, Field(gt=0)]
Penalty = Annotated[float, Field(le=0)]
Parts = dict[str, float]


class WaypointReward(Message):
    version: Annotated[int, Field(ge=1)]
    name: SafeId | None = None
    """Only for versions that were made on page 4."""
    based_on: Annotated[int, Field(ge=1)] | None = None
    progress_per_km: Positive
    fuel_per_kg: Penalty
    fuel_counted: Literal["burned", "needed"] = "burned"
    """"needed" is what the thrust costs in a real engine. JSBSim burns less when the throttle is
    pumped, so counting the burned fuel would reward a trick. See docs/fuel_loophole.md."""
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


def load_waypoint_reward(version: int, data_folder: Path = DATA_FOLDER) -> WaypointReward:
    """Old versions stay available, so that old results can be repeated."""
    own = version >= FIRST_OWN_VERSION
    path = (
        reward_path(version, data_folder)
        if own
        else CONFIG_FOLDER / f"reward.waypoint.v{version}.json"
    )
    if not path.is_file():
        raise ValueError(f"There is no waypoint reward version {version}")
    config = WaypointReward.model_validate_json(path.read_text(encoding="utf-8"))
    if config.version != version:
        raise ValueError(f"{path.name} says that it is version {config.version}")
    return config


def list_waypoint_rewards(data_folder: Path = DATA_FOLDER) -> list[WaypointReward]:
    """The project's own versions first, then those of page 4."""
    built_in = sorted(
        int(path.stem.removeprefix("reward.waypoint.v"))
        for path in CONFIG_FOLDER.glob("reward.waypoint.v*.json")
    )
    numbers = [*built_in, *reward_numbers(data_folder)]
    return [load_waypoint_reward(number, data_folder) for number in numbers]


def save_waypoint_reward(
    name: str, based_on: int, values: dict[str, float], data_folder: Path = DATA_FOLDER
) -> WaypointReward:
    """Changed values always become a new version. No version is ever changed."""
    known = list_waypoint_rewards(data_folder)
    if any(reward.name == name for reward in known):
        raise ValueError(f"There is a reward version with the name {name!r} already")
    base = load_waypoint_reward(based_on, data_folder)
    fresh = {"name": name, "based_on": based_on} | values
    reward = WaypointReward.model_validate(base.model_dump() | fresh)
    label = {"version", "name", "based_on"}
    for other in known:
        if other.model_dump(exclude=label) == reward.model_dump(exclude=label):
            raise ValueError(f"Version {other.version} has exactly these values already")
    version = max([FIRST_OWN_VERSION - 1, *reward_numbers(data_folder)]) + 1
    reward = reward.model_copy(update={"version": version})
    create_only(reward_path(version, data_folder), reward.model_dump_json(indent=1))
    return reward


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
    """What left the tanks."""
    fuel_needed_kg: float
    """What the thrust really costs."""
    waypoints_reached: int
    too_close: bool


@dataclass(frozen=True, slots=True)
class HoldFlown(Flown):
    alt_error_m: float
    heading_error_deg: float
    speed_error_mps: float


def waypoint_reward(flown: WaypointFlown, config: WaypointReward) -> Parts:
    fuel_kg = flown.fuel_kg if config.fuel_counted == "burned" else flown.fuel_needed_kg
    return {
        "progress": config.progress_per_km * flown.progress_m / 1000,
        "fuel": config.fuel_per_kg * fuel_kg,
        "time": config.time_per_decision,
        "smoothness": config.smoothness * roughness(flown.action, flown.previous_action),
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
        "smoothness": config.smoothness * roughness(flown.action, flown.previous_action),
        "limits": config.limit if flown.limit_exceeded else 0.0,
        "failure": config.failure if flown.failed else 0.0,
    }


def roughness(action: Action, previous: Action) -> float:
    """Sum of the squared changes of the three actions."""
    return sum((now - before) ** 2 for now, before in zip(action, previous, strict=True))

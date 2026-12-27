"""Reward versions: read them, and save changed values as a new one. Nothing changes an old one."""

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.options import options_file
from aircraft.api.state import DataFolder
from aircraft.contracts.api import RewardRequest, RewardView
from aircraft.rl.reward import (
    WaypointReward,
    list_waypoint_rewards,
    load_waypoint_reward,
    save_waypoint_reward,
)

router = APIRouter(prefix="/api/rewards", tags=["rewards"])


@router.get("")
async def list_rewards(data: DataFolder) -> list[RewardView]:
    return [view_reward(reward) for reward in list_waypoint_rewards(data)]


@router.post("", status_code=201)
async def save_reward(request: RewardRequest, data: DataFolder) -> RewardView:
    known = {value.name: value for value in options_file().reward_values}
    for name, value in request.values.items():
        limits = known.get(name)
        field = f"values.{name}"
        if limits is None:
            raise ApiError(422, "invalid_request", "This value cannot be changed", field)
        if not limits.min <= value <= limits.max:
            text = f"Must be from {limits.min:g} to {limits.max:g}"
            raise ApiError(422, "invalid_request", text, field)
    try:
        load_waypoint_reward(request.based_on, data)
    except ValueError as error:
        raise ApiError(422, "invalid_request", str(error), "based_on") from error
    try:
        reward = save_waypoint_reward(request.name, request.based_on, request.values, data)
    except ValueError as error:
        raise ApiError(422, "invalid_request", str(error), "name") from error
    return view_reward(reward)


def view_reward(reward: WaypointReward) -> RewardView:
    options = options_file()
    built_in = options.rewards.get(str(reward.version))
    return RewardView(
        version=reward.version,
        name=reward.name or (built_in.name if built_in else f"version {reward.version}"),
        help=built_in.help if built_in else f"Made on this page from version {reward.based_on}.",
        read_only=reward.name is None,
        based_on=reward.based_on,
        honest_fuel=reward.fuel_counted == "needed",
        values={value.name: getattr(reward, value.name) for value in options.reward_values},
    )

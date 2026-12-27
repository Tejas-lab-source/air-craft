"""Several pilots on the same scenarios, scored with the same reward version."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message, SafeId
from aircraft.contracts.training import Interval

Count = Annotated[int, Field(ge=1)]


class PilotResult(Message):
    """Mean values over all scenarios."""

    pilot: str
    score: float
    spread: float
    worst: float
    completed: float
    """Share of the courses that were finished."""
    crash_rate: float
    time_s: float
    fuel_kg: float
    honest_fuel_kg: float
    throttle_travel: float
    rewards: tuple[float, ...]
    """One for each scenario, in the order of the seeds."""


class PairResult(Message):
    """One pilot minus the reference, scenario by scenario."""

    pilot: str
    difference: Interval
    better_on: Annotated[int, Field(ge=0)]


class Comparison(Message):
    version: Literal[1]
    comparison_id: SafeId
    created: str
    stage: str
    reward_version: Count
    first_seed: int
    scenarios: Count
    reference: str
    pilots: tuple[PilotResult, ...]
    pairs: tuple[PairResult, ...]

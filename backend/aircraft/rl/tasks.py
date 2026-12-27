"""The training stages: which task a seed becomes in each of them (PROJECT.md section 15.2)."""

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message
from aircraft.contracts.scenario import Environment, Scenario
from aircraft.control.flight_controller import Target
from aircraft.scenarios.generator import GeneratorConfig, generate_scenario
from aircraft.simulation.geo import wrap_360

STAGES_FILE = Path(__file__).parents[3] / "config" / "training.stages.v1.json"

# PROJECT.md section 16.1. The final test seeds are left out on purpose: training never needs them.
TRAINING_SEEDS = range(0, 1_000_000)
VALIDATION_SEEDS = range(1_000_000, 1_000_100)

Positive = Annotated[float, Field(gt=0)]


class HoldRanges(Message):
    alt_change_max_m: Positive
    heading_change_max_deg: Positive
    speed_change_max_mps: Positive
    time_limit_s: Positive


class Stage(Message):
    task: Literal["hold", "waypoints"]
    wind: bool
    fuel_kg: Positive | None
    """None means the random fuel of the generator."""


class StagesConfig(Message):
    version: Literal[1]
    afterburner: bool
    """Off, because the baseline to beat also flies without afterburner."""
    waypoint_reward_version: Annotated[int, Field(ge=1)]
    """Training and evaluation use this version, unless another one is asked for."""
    hold: HoldRanges
    stages: dict[str, Stage]


def load_stages(path: Path = STAGES_FILE) -> StagesConfig:
    return StagesConfig.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class Task:
    """One episode: a scenario, and for the hold task what to hold."""

    scenario: Scenario
    hold: Target | None


def make_task(stage: Stage, seed: int, generator: GeneratorConfig, hold: HoldRanges) -> Task:
    """The same seed always gives the same task."""
    scenario = generate_scenario(seed, generator)
    (jet,) = scenario.aircraft
    if stage.fuel_kg is not None:
        jet = jet.model_copy(update={"fuel_kg": stage.fuel_kg})
    update: dict[str, object] = {"aircraft": (jet,)}
    if not stage.wind:
        update["environment"] = Environment(wind_mps=0, wind_from_deg=0)
    if stage.task == "waypoints":
        return Task(scenario.model_copy(update=update), hold=None)

    rng = random.Random(f"{seed}/hold")
    start = jet.start
    target = Target(
        alt_m=_inside(start.alt_m + _change(rng, hold.alt_change_max_m), generator.alt_m),
        heading_deg=wrap_360(start.heading_deg + _change(rng, hold.heading_change_max_deg)),
        speed_mps=_inside(
            start.speed_mps + _change(rng, hold.speed_change_max_mps), generator.speed_mps
        ),
    )
    update["time_limit_s"] = hold.time_limit_s
    return Task(scenario.model_copy(update=update), hold=target)


def _change(rng: random.Random, largest: float) -> float:
    return rng.uniform(-largest, largest)


def _inside(value: float, limits: tuple[float, float]) -> float:
    return max(limits[0], min(limits[1], value))

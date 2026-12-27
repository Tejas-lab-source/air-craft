"""Requests and replies of the REST API that no other part of the project needs (section 18.1)."""

from typing import Annotated, Any, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Message, SafeId
from aircraft.contracts.live import RunState
from aircraft.contracts.recording import RunResult
from aircraft.contracts.run_request import PilotChoice, RunRequest
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.training import ModelCard, TrainingJob


class Health(Message):
    status: Literal["ok"]
    versions: dict[str, str]
    busy: str | None
    """The training or evaluation that uses the computer now."""


class ProblemView(Message):
    field: str
    message: str


class ScenarioInfo(Message):
    id: str
    name: str
    read_only: bool


class ScenarioView(Message):
    id: str
    read_only: bool
    scenario: Scenario


class ScenarioSaved(Message):
    id: str
    warnings: tuple[ProblemView, ...]


class ScenarioReport(Message):
    valid: bool
    errors: tuple[ProblemView, ...]
    warnings: tuple[ProblemView, ...]


class RunView(Message):
    run_id: str
    request: RunRequest
    state: RunState
    speed: float
    slower_than_real_time: bool
    sim_time_s: float
    afterburner: bool
    error: str | None
    result: RunResult | None


class RecordingInfo(Message):
    run_id: str
    scenario: str
    pilots: dict[AircraftId, PilotChoice]
    seed: int
    size_kb: int


class ModelView(Message):
    card: ModelCard
    date: str
    reward_version: int
    """Of the training."""
    needs_evaluation: bool
    """True when it was never judged with the reward version that decides now."""
    evaluating: bool
    evaluation_error: str | None


class Work(Message):
    """The evaluation or comparison that is going on, and how many flights are done."""

    kind: Literal["evaluation", "comparison"]
    name: str
    done: int
    total: int
    seconds: float


class RewardView(Message):
    version: int
    name: str
    help: str
    read_only: bool
    based_on: int | None
    honest_fuel: bool
    values: dict[str, float]


class RewardRequest(Message):
    """Values that are left out stay as they are in the version it is based on."""

    name: SafeId
    based_on: int
    values: dict[str, float]


class RewardValue(Message):
    name: str
    label: str
    min: float
    max: float
    help: str


class TrainingOption(Message):
    """One setting for the form of page 4."""

    name: str
    label: str
    group: Literal["basic", "advanced"]
    type: Literal["integer", "number"]
    min: float
    max: float
    help: str
    default: float | None = None


class BuiltInReward(Message):
    name: str
    help: str


class StageText(Message):
    title: str
    help: str
    gate: str


class StageInfo(StageText):
    id: str
    task: Literal["hold", "waypoints"]
    suggested_parent: str | None
    """The newest model that passed the stage before."""


class InputGroup(Message):
    """Some of the 42 numbers that every model sees."""

    name: str
    count: int
    help: str


class TrainingOptionsFile(Message):
    version: Literal[1]
    settings: tuple[TrainingOption, ...]
    reward_values: tuple[RewardValue, ...]
    rewards: dict[str, BuiltInReward]
    stages: dict[str, StageText]
    inputs: tuple[InputGroup, ...]


class TrainingOptions(Message):
    stages: tuple[StageInfo, ...]
    parent_models: tuple[str, ...]
    settings: tuple[TrainingOption, ...]
    reward_values: tuple[RewardValue, ...]
    rewards: tuple[RewardView, ...]
    standard_reward: int
    """It judges every model, whatever that was trained with."""
    inputs: tuple[InputGroup, ...]
    training_scenarios: int
    cores: int
    steps_per_second: float | None
    """Measured in the newest training on this computer."""


class TrainingRequest(Message):
    job_id: SafeId
    stage: str
    parent_model: SafeId | None = None
    seed: Annotated[int, Field(ge=0)] = 0
    note: Annotated[str, Field(max_length=500)] = ""
    reward_version: int | None = None
    first_scenario: Annotated[int, Field(ge=0)] = 0
    scenarios: Annotated[int, Field(ge=1)] = 1_000_000
    settings: Annotated[dict[str, float], Field(default_factory=dict)]


class TrainingView(Message):
    job: TrainingJob
    steps: int
    steps_per_second: float | None
    seconds_left: float | None
    last_update: dict[str, Any] | None
    last_validation: dict[str, Any] | None
    has_model: bool


class ComparisonRequest(Message):
    """There is no field for seeds on purpose: a comparison always uses the validation seeds."""

    pilots: Annotated[list[SafeId], Field(min_length=2, max_length=6)]
    stage: Literal["2", "3"] = "3"
    reward_version: int
    scenarios: Literal[20, 50, 100] = 100

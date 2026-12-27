"""Requests and replies of the REST API that no other part of the project needs (section 18.1)."""

from typing import Annotated, Any, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Message, SafeId
from aircraft.contracts.live import RunState
from aircraft.contracts.recording import RunResult
from aircraft.contracts.run_request import PilotChoice, RunRequest
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.training import ModelCard, TrainingConfig, TrainingJob


class Health(Message):
    status: Literal["ok"]
    versions: dict[str, str]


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
    evaluating: bool
    evaluation_error: str | None


class TrainingOption(Message):
    """One setting for the form of page 4."""

    name: str
    type: Literal["integer", "number"]
    min: float
    max: float
    help: str
    default: float | None = None


class TrainingOptionsFile(Message):
    version: Literal[1]
    options: tuple[TrainingOption, ...]


class TrainingOptions(Message):
    stages: tuple[str, ...]
    parent_models: tuple[str, ...]
    settings: tuple[TrainingOption, ...]
    defaults: TrainingConfig


class TrainingRequest(Message):
    job_id: SafeId
    stage: str
    parent_model: SafeId | None = None
    seed: Annotated[int, Field(ge=0)] = 0
    note: Annotated[str, Field(max_length=500)] = ""
    settings: Annotated[dict[str, float], Field(default_factory=dict)]


class TrainingView(Message):
    job: TrainingJob
    last_update: dict[str, Any] | None
    last_validation: dict[str, Any] | None

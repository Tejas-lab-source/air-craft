"""Files that belong to a training job, and the card that describes a finished model."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message, SafeId

Positive = Annotated[float, Field(gt=0)]
NotNegative = Annotated[float, Field(ge=0)]
Share = Annotated[float, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=1)]
JobStatus = Literal["running", "paused", "stopped", "finished", "failed"]


class TrainingConfig(Message):
    """PPO settings (PROJECT.md section 15.3)."""

    algorithm: Literal["ppo"]
    device: Literal["cpu"]
    n_envs: Count
    n_steps: Count
    batch_size: Count
    n_epochs: Count
    learning_rate: Positive
    gamma: Share
    gae_lambda: Share
    clip_range: Positive
    ent_coef: NotNegative
    vf_coef: NotNegative
    max_grad_norm: Positive
    policy_layers: tuple[Count, ...]
    value_layers: tuple[Count, ...]
    normalize_reward: bool
    normalize_observation: Literal[False]
    """The observation is already scaled to -1 to 1."""
    total_steps: Count
    checkpoint_every_steps: Count
    validate_every_steps: Count


class TrainingJob(Message):
    """Everything needed to understand and continue a job."""

    version: Literal[1]
    job_id: SafeId
    stage: str
    parent_model: SafeId | None
    seed: Annotated[int, Field(ge=0)]
    note: str
    """What this run tries, in a few words."""
    config: TrainingConfig
    status: JobStatus
    git_commit: str | None
    libraries: dict[str, str]
    waypoint_reward_version: Count | None = None
    """None in jobs from before a job could choose it."""
    first_scenario: Annotated[int, Field(ge=0)] = 0
    scenarios: Count = 1_000_000
    """It learns from these training seeds only."""


class Interval(Message):
    """The 95% bootstrap interval of a mean difference."""

    mean: float
    low: float
    high: float


class Decision(Message):
    """The answer to PROJECT.md section 16.3, with a reason for every rule."""

    baseline: str
    accepted: bool
    reasons: tuple[str, ...]
    score_difference: Interval


class Evaluation(Message):
    """How a model did on one set of seeds, next to a baseline on the same seeds."""

    seeds: Literal["validation", "final_test"]
    stage: str
    reward_version: int
    git_commit: str | None
    gate: str
    gate_passed: bool
    score: float
    baseline_scores: dict[str, float]
    decisions: tuple[Decision, ...]
    """One for the tuned rules pilot, and one for the best accepted model if there is one."""
    report: str
    """Name of the report in data/reports."""
    honest_fuel_kg: float | None = None
    throttle_travel: float | None = None
    """How far the throttle moves in one second. None in evaluations from before this field."""


class ModelCard(Message):
    """What a model is and how good it was (PROJECT.md section 16.4)."""

    version: Literal[1]
    model_id: SafeId
    task: Literal["hold", "waypoints"]
    stage: str
    parent_model: SafeId | None
    observation_version: int
    action_version: int
    reward_versions: dict[str, int]
    afterburner: bool
    """Whether it was allowed in training. Fly the model with the same setting."""
    training: TrainingJob
    steps: Count
    """Decisions the network had learned from when this copy was saved."""
    gate: str
    gate_passed: bool
    status: Literal["candidate", "accepted", "rejected"]
    evaluations: tuple[Evaluation, ...] = ()
    """Empty until the model is evaluated."""
    saved_at: str | None = None
    """Date and time, as 2026-12-27T14:05:00. None in older cards."""

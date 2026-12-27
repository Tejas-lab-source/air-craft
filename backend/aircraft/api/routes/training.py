"""Start and control training jobs, in the event loop and so one request at a time."""

import os
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.options import options_file
from aircraft.api.routes.rewards import view_reward
from aircraft.api.state import DataFolder, IdInPath, Jobs
from aircraft.contracts.api import StageInfo, TrainingOptions, TrainingRequest, TrainingView
from aircraft.contracts.training import ModelCard, TrainingConfig, TrainingJob
from aircraft.evaluation.registry import list_cards
from aircraft.rl.jobs import (
    ask_job,
    create_job,
    list_jobs,
    load_training_config,
    measured_speed,
    read_job,
    read_progress,
    seconds_left,
)
from aircraft.rl.reward import list_waypoint_rewards, load_waypoint_reward
from aircraft.rl.tasks import TRAINING_SEEDS, load_stages
from aircraft.storage.files import job_folder, job_ids, model_folder, model_ids

router = APIRouter(prefix="/api", tags=["training"])


@router.get("/training-options")
async def training_options(data: DataFolder) -> TrainingOptions:
    """Everything the form needs, so that a new setting needs no change in the browser."""
    defaults = load_training_config()
    options = options_file()
    stages = load_stages()
    cards = list_cards(data)
    return TrainingOptions(
        stages=tuple(
            StageInfo(
                id=name,
                task=stage.task,
                suggested_parent=_suggested_parent(name, cards),
                **options.stages[name].model_dump(),
            )
            for name, stage in stages.stages.items()
        ),
        parent_models=tuple(card.model_id for card in cards),
        settings=tuple(
            option.model_copy(update={"default": getattr(defaults, option.name)})
            for option in options.settings
        ),
        reward_values=options.reward_values,
        rewards=tuple(view_reward(reward) for reward in list_waypoint_rewards(data)),
        standard_reward=stages.waypoint_reward_version,
        inputs=options.inputs,
        training_scenarios=len(TRAINING_SEEDS),
        cores=os.cpu_count() or 1,
        steps_per_second=_last_speed(data),
    )


def _suggested_parent(stage: str, cards: list[ModelCard]) -> str | None:
    """The newest model that passed the stage before (PROJECT.md section 15.2)."""
    passed = [c for c in cards if c.stage == str(int(stage) - 1) and c.gate_passed]
    return max(passed, key=lambda card: card.saved_at or "").model_id if passed else None


def _last_speed(data_folder: Path) -> float | None:
    """Of the newest training here that has run long enough to be measured."""
    found = [
        (lines[-1].get("at", 0), speed)
        for job_id in job_ids(data_folder)
        if (speed := measured_speed(lines := read_progress(job_id, data_folder))) is not None
    ]
    return max(found)[1] if found else None


@router.get("/training-jobs")
async def list_training_jobs(data: DataFolder, jobs: Jobs) -> list[TrainingView]:
    jobs.look()
    return [_view(job, data) for job in list_jobs(data)]


@router.post("/training-jobs", status_code=201)
async def start_training(request: TrainingRequest, data: DataFolder, jobs: Jobs) -> TrainingView:
    config = _config(request)
    _check_choices(request, data)
    await jobs.let_it_end()
    jobs.check_free()  # before the job gets its folder
    first = request.first_scenario
    try:
        create_job(
            request.job_id,
            request.stage,
            config,
            request.seed,
            request.parent_model,
            request.note,
            data,
            request.reward_version,
            range(first, first + request.scenarios),
        )
    except ValueError as error:
        raise ApiError(422, "invalid_request", str(error)) from error
    jobs.train(request.job_id)
    return _view(read_job(request.job_id, data), data)


@router.post("/training-jobs/{job_id}/{action}", status_code=202)
async def control_training(
    job_id: IdInPath, action: Literal["pause", "resume", "stop"], data: DataFolder, jobs: Jobs
) -> TrainingView:
    jobs.look()
    try:
        job = read_job(job_id, data)
    except ValueError as error:
        raise ApiError(404, "unknown_job", str(error)) from error
    if action != "resume":
        try:
            ask_job(job_id, action, data)
        except ValueError as error:
            raise ApiError(409, "not_running", str(error)) from error
    elif job.status == "finished":
        raise ApiError(409, "finished", f"Job {job_id!r} is finished already")
    else:
        await jobs.let_it_end()
        jobs.train(job_id)
    return _view(read_job(job_id, data), data)


@router.get("/training-jobs/{job_id}/progress")
async def training_progress(job_id: IdInPath, data: DataFolder) -> list[dict[str, Any]]:
    """Every line so far, for the curves of a training that is over."""
    try:
        read_job(job_id, data)
    except ValueError as error:
        raise ApiError(404, "unknown_job", str(error)) from error
    return read_progress(job_id, data)


def _check_choices(request: TrainingRequest, data_folder: Path) -> None:
    """Each mistake names its own field, so the page can show it there."""

    def refuse(field: str, message: str) -> ApiError:
        return ApiError(422, "invalid_request", message, field)

    if job_folder(request.job_id, data_folder).exists():
        raise refuse("job_id", "There is a training with this name already")
    if model_folder(request.job_id, data_folder).exists():
        raise refuse("job_id", "There is a model with this name already")
    if request.stage not in load_stages().stages:
        raise refuse("stage", "There is no such stage")
    if request.parent_model is not None and request.parent_model not in model_ids(data_folder):
        raise refuse("parent_model", "There is no such model")
    if request.first_scenario + request.scenarios > len(TRAINING_SEEDS):
        raise refuse(
            "scenarios",
            f"A pilot may only learn from the training scenarios 0 to {len(TRAINING_SEEDS) - 1:,}. "
            "The others are kept to judge it",
        )
    if request.reward_version is not None:
        try:
            load_waypoint_reward(request.reward_version, data_folder)
        except ValueError as error:
            raise refuse("reward_version", str(error)) from error


def _config(request: TrainingRequest) -> TrainingConfig:
    """The default settings with the wanted changes, each checked against its allowed range."""
    options = {option.name: option for option in options_file().settings}
    values = load_training_config().model_dump()
    for name, value in request.settings.items():
        field = f"settings.{name}"
        option = options.get(name)
        if option is None:
            raise ApiError(422, "invalid_request", "This setting cannot be changed", field)
        if not option.min <= value <= option.max:
            text = f"Must be from {option.min:g} to {option.max:g}"
            raise ApiError(422, "invalid_request", text, field)
        if option.type == "integer":
            if value != int(value):
                raise ApiError(422, "invalid_request", "Must be a whole number", field)
            value = int(value)
        values[name] = value
    if values["batch_size"] > values["n_envs"] * values["n_steps"]:
        text = "Must not be more than the flights at once times the decisions per flight"
        raise ApiError(422, "invalid_request", text, "settings.batch_size")
    return TrainingConfig.model_validate(values)


def _view(job: TrainingJob, data_folder: Path) -> TrainingView:
    lines = read_progress(job.job_id, data_folder)

    def last(kind: str) -> dict[str, object] | None:
        return next((line for line in reversed(lines) if line["type"] == kind), None)

    return TrainingView(
        job=job,
        steps=lines[-1]["steps"] if lines else 0,
        steps_per_second=measured_speed(lines),
        seconds_left=seconds_left(job, lines),
        last_update=last("update"),
        last_validation=last("validation"),
        has_model=job.job_id in model_ids(data_folder),
    )

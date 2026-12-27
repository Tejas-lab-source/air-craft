"""Start and control training jobs, in the event loop and so one request at a time."""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.state import DataFolder, IdInPath, Jobs
from aircraft.contracts.api import (
    TrainingOption,
    TrainingOptions,
    TrainingOptionsFile,
    TrainingRequest,
    TrainingView,
)
from aircraft.contracts.training import TrainingConfig, TrainingJob
from aircraft.rl.jobs import (
    ask_job,
    create_job,
    list_jobs,
    load_training_config,
    read_job,
    read_progress,
)
from aircraft.rl.tasks import load_stages
from aircraft.storage.files import model_ids

router = APIRouter(prefix="/api", tags=["training"])

OPTIONS_FILE = Path(__file__).parents[4] / "config" / "training.options.v1.json"


@router.get("/training-options")
async def training_options(data: DataFolder) -> TrainingOptions:
    """Everything the form needs, so that a new setting needs no change in the browser."""
    defaults = load_training_config()
    return TrainingOptions(
        stages=tuple(load_stages().stages),
        parent_models=tuple(model_ids(data)),
        settings=tuple(
            option.model_copy(update={"default": getattr(defaults, option.name)})
            for option in _options()
        ),
        defaults=defaults,
    )


@router.get("/training-jobs")
async def list_training_jobs(data: DataFolder, jobs: Jobs) -> list[TrainingView]:
    jobs.look()
    return [_view(job, data) for job in list_jobs(data)]


@router.post("/training-jobs", status_code=201)
async def start_training(request: TrainingRequest, data: DataFolder, jobs: Jobs) -> TrainingView:
    config = _config(request)
    jobs.check_free()  # before the job gets its folder
    try:
        create_job(
            request.job_id,
            request.stage,
            config,
            request.seed,
            request.parent_model,
            request.note,
            data,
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
        jobs.train(job_id)
    return _view(read_job(job_id, data), data)


def _options() -> tuple[TrainingOption, ...]:
    text = OPTIONS_FILE.read_text(encoding="utf-8")
    return TrainingOptionsFile.model_validate_json(text).options


def _config(request: TrainingRequest) -> TrainingConfig:
    """The default settings with the wanted changes, each checked against its allowed range."""
    options = {option.name: option for option in _options()}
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
    return TrainingConfig.model_validate(values)


def _view(job: TrainingJob, data_folder: Path) -> TrainingView:
    lines = read_progress(job.job_id, data_folder)

    def last(kind: str) -> dict[str, object] | None:
        return next((line for line in reversed(lines) if line["type"] == kind), None)

    return TrainingView(job=job, last_update=last("update"), last_validation=last("validation"))

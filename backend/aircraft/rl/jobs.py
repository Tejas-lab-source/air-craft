"""The files of a training job. Needs no PyTorch, so the API server can use it as well."""

import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped]

from aircraft.contracts.training import TrainingConfig, TrainingJob
from aircraft.recording.recorder import git_commit
from aircraft.rl.reward import load_waypoint_reward
from aircraft.rl.tasks import TRAINING_SEEDS, load_stages
from aircraft.storage.files import (
    DATA_FOLDER,
    job_folder,
    job_ids,
    model_folder,
    policy_file,
    replace_text,
)

CONFIG_FILE = Path(__file__).parents[3] / "config" / "training.default.json"


def load_training_config(path: Path = CONFIG_FILE) -> TrainingConfig:
    return TrainingConfig.model_validate_json(path.read_text(encoding="utf-8"))


def create_job(
    job_id: str,
    stage: str,
    config: TrainingConfig,
    seed: int,
    parent_model: str | None,
    note: str,
    data_folder: Path = DATA_FOLDER,
    reward_version: int | None = None,
    scenarios: range = TRAINING_SEEDS,
) -> TrainingJob:
    folder = job_folder(job_id, data_folder)
    if folder.exists():
        raise ValueError(f"Job {job_id!r} exists already: use another ID, or train resume")
    if model_folder(job_id, data_folder).exists():
        raise ValueError(f"There is a model {job_id!r} already, and it would be replaced")
    if not (scenarios and scenarios[0] in TRAINING_SEEDS and scenarios[-1] in TRAINING_SEEDS):
        raise ValueError("A pilot may only learn from the training seeds")
    reward = load_waypoint_reward(
        reward_version or load_stages().waypoint_reward_version, data_folder
    )
    if stage not in load_stages().stages:
        raise ValueError(f"Unknown stage {stage!r}")
    if parent_model is not None:
        policy_file(parent_model, data_folder)  # a clear error now, not after the start
    job = TrainingJob(
        version=1,
        job_id=job_id,
        stage=stage,
        parent_model=parent_model,
        seed=seed,
        note=note,
        config=config,
        status="paused",
        git_commit=git_commit(),
        libraries={
            name: version(name) for name in ("torch", "stable_baselines3", "gymnasium", "jsbsim")
        },
        waypoint_reward_version=reward.version,
        first_scenario=scenarios.start,
        scenarios=len(scenarios),
    )
    folder.mkdir(parents=True)
    write_job(job, data_folder)
    return job


def ask_job(job_id: str, wish: str, data_folder: Path = DATA_FOLDER) -> None:
    """Leave a note for the running job. It reads the note after its current update."""
    job = read_job(job_id, data_folder)
    if job.status != "running":
        raise ValueError(f"Job {job_id!r} is not running, it is {job.status}")
    replace_text(job_folder(job_id, data_folder) / "control.txt", wish)


def read_job(job_id: str, data_folder: Path = DATA_FOLDER) -> TrainingJob:
    path = job_folder(job_id, data_folder) / "job.json"
    if not path.is_file():
        raise ValueError(f"There is no training job {job_id!r}")
    return TrainingJob.model_validate_json(path.read_text(encoding="utf-8"))


def write_job(job: TrainingJob, data_folder: Path = DATA_FOLDER) -> None:
    path = job_folder(job.job_id, data_folder) / "job.json"
    replace_text(path, job.model_dump_json(indent=1))


def read_progress(job_id: str, data_folder: Path = DATA_FOLDER) -> list[dict[str, Any]]:
    path = job_folder(job_id, data_folder) / "progress.jsonl"
    if not path.is_file():
        return []
    lines = []
    for text in path.read_text(encoding="utf-8").splitlines():
        try:
            lines.append(json.loads(text))
        except json.JSONDecodeError:
            break  # the last line was cut off by a crash
    return lines


def forget_wishes(job_id: str, data_folder: Path = DATA_FOLDER) -> None:
    """Drop an old request to pause that nobody carried out. It would stop a resumed job."""
    (job_folder(job_id, data_folder) / "control.txt").unlink(missing_ok=True)


def write_process(job_id: str, pid: int | None = None, data_folder: Path = DATA_FOLDER) -> None:
    """Note which process works on this job, by default this one. The start time tells it from a
    later process that happens to get the same number."""
    process = psutil.Process(pid)
    note = {"pid": process.pid, "started": process.create_time()}
    path = job_folder(job_id, data_folder) / "process.json"
    replace_text(path, json.dumps(note))


def is_alive(job_id: str, data_folder: Path = DATA_FOLDER) -> bool:
    """Whether the process that worked on this job still exists."""
    path = job_folder(job_id, data_folder) / "process.json"
    try:
        note = json.loads(path.read_text(encoding="utf-8"))
        return bool(psutil.Process(note["pid"]).create_time() == note["started"])
    except (OSError, ValueError, KeyError, psutil.Error):
        return False


def list_jobs(data_folder: Path = DATA_FOLDER) -> list[TrainingJob]:
    """All jobs. A job whose process died without a word is marked as failed first."""
    jobs = []
    for job_id in job_ids(data_folder):
        job = read_job(job_id, data_folder)
        if job.status == "running" and not is_alive(job_id, data_folder):
            job = job.model_copy(update={"status": "failed"})
            write_job(job, data_folder)
        jobs.append(job)
    return jobs


def measured_speed(lines: list[dict[str, Any]]) -> float | None:
    """Decisions per second since the last start, with the time of all checks. None at first."""
    starts = [index for index, line in enumerate(lines) if line["type"] == "start"]
    timed = [line for line in lines[starts[-1] :] if "at" in line] if starts else []
    if len(timed) < 3:  # the first round alone tells little
        return None
    seconds = timed[-1]["at"] - timed[0]["at"]
    steps = timed[-1]["steps"] - timed[0]["steps"]
    return float(steps / seconds) if seconds > 0 and steps > 0 else None


def seconds_left(job: TrainingJob, lines: list[dict[str, Any]]) -> float | None:
    """From the measured speed. The last check of the finished pilot comes on top."""
    speed = measured_speed(lines)
    if speed is None or job.status != "running":
        return None
    return max(0, job.config.total_steps - int(lines[-1]["steps"])) / speed

"""Where every data file lives. Every ID is checked before it becomes part of a path.

Other modules may write data files, but only to paths that they get from here (PROJECT.md section
17.3). `test_storage_rule.py` checks it.
"""

import gzip
import os
import re
import time
import zlib
from pathlib import Path
from typing import NamedTuple

DATA_FOLDER = Path(__file__).parents[3] / "data"
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def check_id(name: str) -> str:
    if not _SAFE_ID.fullmatch(name):
        raise ValueError(
            f"{name!r} is not a valid ID: use 1 to 64 letters, digits, hyphens and underscores"
        )
    return name


def replace_text(path: Path, text: str) -> None:
    """Write a file in one step, so that another process never reads half of it.

    Windows refuses the step while somebody is reading the old file. That takes only a moment.
    """
    new = path.with_name(f"{path.name}.{os.getpid()}.new")
    new.write_text(text, encoding="utf-8")
    for _ in range(50):
        try:
            new.replace(path)
            return
        except PermissionError:
            time.sleep(0.02)
    new.replace(path)


def job_folder(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """Checkpoints and progress of one training job."""
    return data_folder / "training" / check_id(job_id)


def job_file(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return job_folder(job_id, data_folder) / "job.json"


def progress_file(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """One line for every update and every check."""
    return job_folder(job_id, data_folder) / "progress.jsonl"


def wish_file(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """A request to pause or stop, for the process that works on the job."""
    return job_folder(job_id, data_folder) / "control.txt"


def process_file(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """Which process works on the job."""
    return job_folder(job_id, data_folder) / "process.json"


def curves_file(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return job_folder(job_id, data_folder) / "curves.png"


def checkpoint_file(job_id: str, steps: int, data_folder: Path = DATA_FOLDER) -> Path:
    return job_folder(job_id, data_folder) / "checkpoints" / f"step_{steps:09}.zip"


def last_checkpoint(job_id: str, data_folder: Path = DATA_FOLDER) -> Path | None:
    checkpoints = (job_folder(job_id, data_folder) / "checkpoints").glob("step_*.zip")
    return max(checkpoints, default=None)


def rewards_file(checkpoint: Path) -> Path:
    """The reward statistics that belong to a checkpoint."""
    return checkpoint.with_suffix(".pkl")


def unfinished_file(path: Path) -> Path:
    """Where a large file is written first. It gets its real name when it is complete."""
    return path.with_suffix(".part")


def model_folder(model_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return data_folder / "models" / check_id(model_id)


def card_file(model_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return model_folder(model_id, data_folder) / "model.json"


class ModelFiles(NamedTuple):
    policy: Path
    rewards: Path


def model_files(model_id: str, data_folder: Path = DATA_FOLDER) -> ModelFiles:
    """Where the network and its reward statistics belong, also before they exist."""
    folder = model_folder(model_id, data_folder)
    return ModelFiles(folder / "policy.zip", folder / "normalization.pkl")


def job_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    return sorted(job.parent.name for job in (data_folder / "training").glob("*/job.json"))


def scenario_path(scenario_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """A scenario that somebody saved. The presets are somewhere else and stay read-only."""
    return data_folder / "scenarios" / f"{check_id(scenario_id)}.json"


def scenario_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    return sorted(path.stem for path in (data_folder / "scenarios").glob("*.json"))


def recording_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    """The newest first."""
    paths = (data_folder / "recordings").glob("*.jsonl.gz")
    newest = sorted(paths, key=lambda path: path.stat().st_mtime, reverse=True)
    return [path.name.removesuffix(".jsonl.gz") for path in newest]


def read_first_recording_line(run_id: str, data_folder: Path = DATA_FOLDER) -> bytes:
    """Only the header, without unpacking the whole file."""
    with recording_path(run_id, data_folder).open("rb") as file:
        packed = file.read(65536)
    try:
        text = zlib.decompressobj(wbits=31).decompress(packed)
    except zlib.error as error:
        raise ValueError(f"{run_id!r} is not a recording") from error
    return text.split(b"\n", 1)[0]


def reward_path(version: int, data_folder: Path = DATA_FOLDER) -> Path:
    """A reward version that somebody made on page 4. The project's own ones are in config/."""
    return data_folder / "rewards" / f"waypoint.v{version}.json"


def reward_numbers(data_folder: Path = DATA_FOLDER) -> list[int]:
    paths = (data_folder / "rewards").glob("waypoint.v*.json")
    return sorted(int(path.stem.removeprefix("waypoint.v")) for path in paths)


def create_only(path: Path, text: str) -> None:
    """Write a new file. Fails when it exists, so nothing can ever be replaced this way."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


def comparison_path(comparison_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return data_folder / "comparisons" / f"{check_id(comparison_id)}.json"


def comparison_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    """The newest first: the names begin with the date."""
    return sorted((p.stem for p in (data_folder / "comparisons").glob("*.json")), reverse=True)


def work_path(data_folder: Path = DATA_FOLDER) -> Path:
    """How far the present evaluation or comparison is."""
    return data_folder / "work.json"


class ReportFiles(NamedTuple):
    text: Path
    results: Path
    differences: Path
    flight: Path


def report_files(name: str, data_folder: Path = DATA_FOLDER) -> ReportFiles:
    folder = data_folder / "reports" / check_id(name)
    return ReportFiles(
        folder / "report.md",
        folder / "results.json",
        folder / "differences.png",
        folder / "flight.png",
    )


def step_test_plot(name: str, data_folder: Path = DATA_FOLDER) -> Path:
    return data_folder / "step_tests" / f"{check_id(name)}.png"


def hold_plot(pilot: str, seed: int, data_folder: Path = DATA_FOLDER) -> Path:
    """Pilots such as model:hold-1 have signs that a file name must not have."""
    name = check_id(re.sub(r"[^A-Za-z0-9_-]", "_", pilot))
    return data_folder / "hold" / f"{name}_{seed}.png"


def model_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    """Every model that has a card, in alphabetical order."""
    return sorted(card.parent.name for card in (data_folder / "models").glob("*/model.json"))


def policy_file(model_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    path = model_files(model_id, data_folder).policy
    if not path.is_file():
        raise ValueError(f"There is no model {model_id!r} in {path.parent.parent}")
    return path


def recording_path(run_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    check_id(run_id)
    return data_folder / "recordings" / f"{run_id}.jsonl.gz"


def recording_map_path(run_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """The picture that belongs to a recording."""
    recording_path(run_id, data_folder)  # checks the ID
    return data_folder / "recordings" / f"{run_id}.png"


def write_baseline(text: str, data_folder: Path = DATA_FOLDER) -> Path:
    path = data_folder / "baselines" / "rules_pilot.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def create_recording(run_id: str, data_folder: Path = DATA_FOLDER) -> gzip.GzipFile:
    """Open a new recording for writing. An older one with the same ID is replaced."""
    path = recording_path(run_id, data_folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Without a time stamp and file name inside, the same run always gives the same file.
    return _OwnedGzip(path)


def read_recording_lines(run_id: str, data_folder: Path = DATA_FOLDER) -> list[bytes]:
    """All complete lines, also when the file was cut off by a crash."""
    raw = recording_path(run_id, data_folder).read_bytes()
    unpack = zlib.decompressobj(wbits=31)  # 31 means gzip format
    text = bytearray()
    for start in range(0, len(raw), 65536):
        try:
            text += unpack.decompress(raw[start : start + 65536])
        except zlib.error:
            break  # damaged from here on: keep what came before
    *lines, _incomplete = bytes(text).split(b"\n")
    return lines


class _OwnedGzip(gzip.GzipFile):
    """A gzip file that also closes the real file below it."""

    def __init__(self, path: Path) -> None:
        self._raw = path.open("wb")
        super().__init__(filename="", mode="wb", fileobj=self._raw, mtime=0)

    def close(self) -> None:
        super().close()
        self._raw.close()

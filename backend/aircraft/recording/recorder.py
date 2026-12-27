"""Writes a run to a compressed file, one JSON message per line."""

import platform
import subprocess
from importlib.metadata import version
from pathlib import Path
from types import TracebackType
from typing import Self

from aircraft.contracts.base import AircraftId, Message
from aircraft.contracts.events import Event
from aircraft.contracts.recording import RecordingHeader, RunResult
from aircraft.contracts.run_request import PilotChoice
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot
from aircraft.storage.files import DATA_FOLDER, create_recording

LINES_PER_FLUSH = 30  # about one second, so a crash loses very little


def make_header(
    run_id: str,
    scenario: Scenario,
    pilots: dict[AircraftId, PilotChoice],
    seed: int,
    afterburner: bool,
) -> RecordingHeader:
    return RecordingHeader(
        type="header",
        version=1,
        run_id=run_id,
        scenario=scenario,
        pilots=pilots,
        seed=seed,
        afterburner=afterburner,
        versions={
            "python": platform.python_version(),
            "jsbsim": version("jsbsim"),
            "system": platform.system(),
        },
        git_commit=git_commit(),
    )


class Recorder:
    """Use it in a `with` block, so the file is closed even when the run fails."""

    def __init__(self, header: RecordingHeader, data_folder: Path = DATA_FOLDER) -> None:
        self._file = create_recording(header.run_id, data_folder)
        self._lines = 0
        self._write(header)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._file.close()

    def write(self, message: Snapshot | Event) -> None:
        self._write(message)

    def finish(self, result: RunResult) -> None:
        self._write(result)

    def _write(self, message: Message) -> None:
        self._file.write(message.model_dump_json().encode() + b"\n")
        self._lines += 1
        if self._lines % LINES_PER_FLUSH == 0:
            self._file.flush()


def git_commit() -> str | None:
    """The code version. "+changes" means that files were edited after that commit."""

    def git(*arguments: str) -> str:
        done = subprocess.run(
            ["git", *arguments],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    try:
        commit = git("rev-parse", "HEAD")
        return f"{commit}+changes" if git("status", "--porcelain") else commit
    except (OSError, subprocess.CalledProcessError):
        return None  # git is not installed, or this is not a repository

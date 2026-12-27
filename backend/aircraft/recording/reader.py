"""Reads a recording back."""

from dataclasses import dataclass
from pathlib import Path

from aircraft.contracts.events import Event
from aircraft.contracts.recording import RECORDING_LINE, RecordingHeader, RunResult
from aircraft.contracts.snapshot import Snapshot
from aircraft.storage.files import DATA_FOLDER, read_recording_lines


@dataclass(frozen=True, slots=True)
class Recording:
    header: RecordingHeader
    messages: tuple[Snapshot | Event, ...]
    result: RunResult | None
    """None when the recording was cut off before the end."""


def read_recording(run_id: str, data_folder: Path = DATA_FOLDER) -> Recording:
    lines = [
        RECORDING_LINE.validate_json(line) for line in read_recording_lines(run_id, data_folder)
    ]
    if not lines or not isinstance(lines[0], RecordingHeader):
        raise ValueError(f"Recording {run_id!r} has no header, so it cannot be opened")
    last = lines[-1]
    return Recording(
        header=lines[0],
        messages=tuple(line for line in lines if isinstance(line, Snapshot | Event)),
        result=last if isinstance(last, RunResult) else None,
    )

"""List and load recordings."""

import gzip

from fastapi import APIRouter, Response

from aircraft.api.errors import ApiError
from aircraft.api.state import DataFolder, IdInPath
from aircraft.contracts.api import RecordingInfo
from aircraft.contracts.recording import RECORDING_LINE, RecordingHeader
from aircraft.storage.files import (
    read_first_recording_line,
    read_recording_lines,
    recording_ids,
    recording_path,
)

router = APIRouter(prefix="/api/recordings", tags=["recordings"])


@router.get("")
def list_recordings(data: DataFolder) -> list[RecordingInfo]:
    """The newest first. A file that cannot be read is left out."""
    found = []
    for run_id in recording_ids(data):
        try:
            header = RECORDING_LINE.validate_json(read_first_recording_line(run_id, data))
        except (ValueError, OSError):
            continue
        if isinstance(header, RecordingHeader):
            found.append(
                RecordingInfo(
                    run_id=run_id,
                    scenario=header.scenario.name,
                    pilots=header.pilots,
                    seed=header.seed,
                    size_kb=recording_path(run_id, data).stat().st_size // 1024,
                )
            )
    return found


@router.get("/{run_id}", response_class=Response)
def load_recording(run_id: IdInPath, data: DataFolder) -> Response:
    """The whole recording, one JSON message per line. It travels compressed, and the browser
    unpacks it by itself. A cut-off file is repaired by leaving out its broken end."""
    if not recording_path(run_id, data).is_file():
        raise ApiError(404, "unknown_recording", f"There is no recording {run_id!r}")
    text = b"".join(line + b"\n" for line in read_recording_lines(run_id, data))
    return Response(
        gzip.compress(text, compresslevel=1),
        media_type="application/x-ndjson",
        headers={"Content-Encoding": "gzip"},
    )

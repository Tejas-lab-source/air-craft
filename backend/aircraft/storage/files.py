"""Where recordings live. Every ID is checked before it becomes part of a path."""

import gzip
import re
import zlib
from pathlib import Path

DATA_FOLDER = Path(__file__).parents[3] / "data"
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def check_id(name: str) -> str:
    if not _SAFE_ID.fullmatch(name):
        raise ValueError(
            f"{name!r} is not a valid ID: use 1 to 64 letters, digits, hyphens and underscores"
        )
    return name


def job_folder(job_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    """Checkpoints and progress of one training job."""
    return data_folder / "training" / check_id(job_id)


def model_folder(model_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    return data_folder / "models" / check_id(model_id)


def report_folder(name: str, data_folder: Path = DATA_FOLDER) -> Path:
    return data_folder / "reports" / check_id(name)


def model_ids(data_folder: Path = DATA_FOLDER) -> list[str]:
    """Every model that has a card, in alphabetical order."""
    return sorted(card.parent.name for card in (data_folder / "models").glob("*/model.json"))


def policy_file(model_id: str, data_folder: Path = DATA_FOLDER) -> Path:
    path = model_folder(model_id, data_folder) / "policy.zip"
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

"""What page 4 may offer: names, limits and one sentence for each setting."""

from functools import cache
from pathlib import Path

from aircraft.contracts.api import TrainingOptionsFile

OPTIONS_FILE = Path(__file__).parents[3] / "config" / "training.options.v1.json"


@cache
def options_file() -> TrainingOptionsFile:
    return TrainingOptionsFile.model_validate_json(OPTIONS_FILE.read_text(encoding="utf-8"))

"""Reads scenario files. It never writes one, so the presets stay as they are."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from aircraft.contracts.scenario import Scenario
from aircraft.scenarios.validator import Problem, validate

PRESET_FOLDER = Path(__file__).parents[3] / "scenarios" / "presets"
PRESET_IDS = tuple(f"preset_{number}" for number in range(1, 7))
QUICK_RACE_ID = "quick_race"
"""A short race for page 3. It is not one of the six presets, and has its own file."""
BUILT_IN_IDS = (*PRESET_IDS, QUICK_RACE_ID)


class ScenarioError(ValueError):
    """The scenario cannot be used. `errors` holds every reason."""

    def __init__(self, errors: tuple[Problem, ...]) -> None:
        self.errors = errors
        super().__init__("; ".join(f"{error.field}: {error.message}" for error in errors))


@dataclass(frozen=True, slots=True)
class LoadedScenario:
    scenario: Scenario
    warnings: tuple[Problem, ...]


def parse_scenario(text: str) -> LoadedScenario:
    """Turn JSON text into a checked scenario, or raise ScenarioError with all its problems."""
    try:
        scenario = Scenario.model_validate_json(text)
    except ValidationError as error:
        problems = [Problem(_field(e["loc"]), e["msg"]) for e in error.errors()]
        raise ScenarioError(tuple(problems)) from error
    report = validate(scenario)
    if report.errors:
        raise ScenarioError(report.errors)
    return LoadedScenario(scenario, report.warnings)


def load_scenario(path: Path) -> LoadedScenario:
    # "-sig" also accepts the invisible mark that some Windows editors put at the start.
    return parse_scenario(path.read_text(encoding="utf-8-sig"))


def load_preset(preset_id: str) -> LoadedScenario:
    """One of the presets, or the quick race."""
    if preset_id == QUICK_RACE_ID:
        return load_scenario(PRESET_FOLDER.parent / f"{QUICK_RACE_ID}.json")
    if preset_id not in PRESET_IDS:
        raise ValueError(f"Unknown preset {preset_id!r}: use one of {', '.join(BUILT_IN_IDS)}")
    return load_scenario(PRESET_FOLDER / f"{preset_id}.json")


def _field(location: tuple[int | str, ...]) -> str:
    """("aircraft", 1, "fuel_kg") becomes "aircraft[1].fuel_kg"."""
    field = ""
    for part in location:
        if isinstance(part, int):
            field += f"[{part}]"
        else:
            field += f".{part}" if field else part
    return field or "file"

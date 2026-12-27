"""List, read, check, save and delete scenarios."""

import re
from pathlib import Path

from fastapi import APIRouter, Request

from aircraft.api.errors import ApiError
from aircraft.api.state import DataFolder, IdInPath
from aircraft.contracts.api import (
    ProblemView,
    ScenarioInfo,
    ScenarioReport,
    ScenarioSaved,
    ScenarioView,
)
from aircraft.contracts.scenario import Scenario
from aircraft.scenarios.loader import (
    BUILT_IN_IDS,
    LoadedScenario,
    ScenarioError,
    load_preset,
    load_scenario,
    parse_scenario,
)
from aircraft.scenarios.validator import Problem
from aircraft.storage.files import replace_text, scenario_ids, scenario_path

router = APIRouter(prefix="/api/scenarios", tags=["scenarios"])


def find_scenario(scenario_id: str, data_folder: Path) -> LoadedScenario:
    if scenario_id in BUILT_IN_IDS:
        return load_preset(scenario_id)
    path = scenario_path(scenario_id, data_folder)
    if not path.is_file():
        raise ApiError(404, "unknown_scenario", f"There is no scenario {scenario_id!r}")
    return load_scenario(path)


@router.get("")
def list_scenarios(data: DataFolder) -> list[ScenarioInfo]:
    presets = [
        ScenarioInfo(id=name, name=load_preset(name).scenario.name, read_only=True)
        for name in BUILT_IN_IDS
    ]
    saved = []
    for scenario_id in scenario_ids(data):
        text = scenario_path(scenario_id, data).read_text(encoding="utf-8")
        name = Scenario.model_validate_json(text).name
        saved.append(ScenarioInfo(id=scenario_id, name=name, read_only=False))
    return presets + saved


@router.get("/{scenario_id}")
def read_scenario(scenario_id: IdInPath, data: DataFolder) -> ScenarioView:
    return ScenarioView(
        id=scenario_id,
        read_only=scenario_id in BUILT_IN_IDS,
        scenario=find_scenario(scenario_id, data).scenario,
    )


@router.post("/validate")
async def validate(request: Request) -> ScenarioReport:
    try:
        loaded = parse_scenario((await request.body()).decode("utf-8", errors="replace"))
    except ScenarioError as error:
        return ScenarioReport(valid=False, errors=_view(error.errors), warnings=())
    return ScenarioReport(valid=True, errors=(), warnings=_view(loaded.warnings))


@router.post("", status_code=201)
async def save_scenario(request: Request, data: DataFolder) -> ScenarioSaved:
    """Save a valid scenario under a new ID that is made from its name."""
    try:
        loaded = parse_scenario((await request.body()).decode("utf-8", errors="replace"))
    except ScenarioError as error:
        first = error.errors[0]
        raise ApiError(422, "invalid_scenario", first.message, first.field) from error
    base = re.sub(r"[^a-z0-9]+", "-", loaded.scenario.name.lower()).strip("-")[:50] or "scenario"
    number, scenario_id = 1, base
    while scenario_id in BUILT_IN_IDS or scenario_path(scenario_id, data).exists():
        number += 1
        scenario_id = f"{base}-{number}"
    path = scenario_path(scenario_id, data)
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_text(path, loaded.scenario.model_dump_json(indent=2))
    return ScenarioSaved(id=scenario_id, warnings=_view(loaded.warnings))


@router.delete("/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: IdInPath, data: DataFolder) -> None:
    if scenario_id in BUILT_IN_IDS:
        raise ApiError(403, "read_only", "The presets cannot be deleted")
    path = scenario_path(scenario_id, data)
    if not path.is_file():
        raise ApiError(404, "unknown_scenario", f"There is no scenario {scenario_id!r}")
    path.unlink()


def _view(problems: tuple[Problem, ...]) -> tuple[ProblemView, ...]:
    return tuple(ProblemView(field=p.field, message=p.message) for p in problems)

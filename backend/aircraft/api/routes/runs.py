"""Start a run and read its status. Pausing and stopping go through the WebSocket."""

from pathlib import Path

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.routes.scenarios import find_scenario
from aircraft.api.state import DataFolder, IdInPath, Runs
from aircraft.contracts.api import RunView
from aircraft.contracts.run_request import ModelPilotChoice, RunRequest
from aircraft.evaluation.registry import read_card
from aircraft.scenarios.loader import ScenarioError

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.post("", status_code=201)
async def start_run(request: RunRequest, runs: Runs, data: DataFolder) -> RunView:
    """Answers at once. The run itself needs a moment to start, longer with a trained model."""
    try:
        scenario = find_scenario(request.scenario_id, data).scenario
    except ScenarioError as error:
        raise ApiError(422, "invalid_scenario", str(error), "scenario_id") from error
    ids = {jet.id for jet in scenario.aircraft}
    if request.pilots.keys() != ids:
        raise ApiError(
            422, "invalid_request", f"Choose a pilot for exactly {sorted(ids)}", "pilots"
        )
    return runs.start(request, scenario, _afterburner(request, data)).view()


@router.get("/{run_id}")
async def read_run(run_id: IdInPath, runs: Runs) -> RunView:
    return runs.get(run_id).view()


def _afterburner(request: RunRequest, data_folder: Path) -> bool:
    """Allowed, unless a model takes part that was trained without it. Then both jets fly without,
    because one jet with afterburner against one without would not be a fair race."""
    allowed = True
    for name, choice in request.pilots.items():
        if isinstance(choice, ModelPilotChoice):
            try:
                card = read_card(choice.model_id, data_folder)
            except ValueError as error:
                raise ApiError(
                    422, "unknown_model", str(error), f"pilots.{name}.model_id"
                ) from error
            allowed = allowed and card.afterburner
    return allowed

"""List, read and judge trained models. In the event loop, so one request at a time."""

import os
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.managers import JobManager
from aircraft.api.state import DataFolder, IdInPath, Jobs
from aircraft.contracts.api import ModelView
from aircraft.contracts.training import ModelCard
from aircraft.evaluation.registry import list_cards, read_card, settle
from aircraft.rl.tasks import load_stages
from aircraft.storage.files import policy_file

router = APIRouter(prefix="/api/models", tags=["models"])

PROCESSES = max(1, min(6, (os.cpu_count() or 2) - 1))
"""For evaluations and comparisons. One core stays free for the page and the server."""
JUDGED_ON = "3"  # the stage with wind and varied fuel


@router.get("")
async def list_models(data: DataFolder, jobs: Jobs) -> list[ModelView]:
    jobs.look()
    return [_view(card, jobs, data) for card in list_cards(data)]


@router.get("/{model_id}")
async def read_model(model_id: IdInPath, data: DataFolder, jobs: Jobs) -> ModelView:
    jobs.look()
    return _view(_find(model_id, data), jobs, data)


@router.post("/{model_id}/evaluate", status_code=202)
async def evaluate_model(model_id: IdInPath, data: DataFolder, jobs: Jobs) -> ModelView:
    """Fly the 100 validation courses. The result appears in the model's card after some minutes.

    The final test cannot be started here: it counts only once, and never for tuning."""
    card = _find(model_id, data)
    await jobs.let_it_end()
    jobs.evaluate(model_id, PROCESSES)
    return _view(card, jobs, data)


@router.post("/{model_id}/decide")
async def decide_model(model_id: IdInPath, data: DataFolder, jobs: Jobs) -> ModelView:
    """Accept or reject it. The evaluation decides, not the person who asks."""
    _find(model_id, data)
    try:
        card = settle(model_id, JUDGED_ON, data)
    except ValueError as error:
        raise ApiError(409, "needs_evaluation", str(error)) from error
    return _view(card, jobs, data)


def _find(model_id: str, data_folder: Path) -> ModelCard:
    try:
        return read_card(model_id, data_folder)
    except ValueError as error:
        raise ApiError(404, "unknown_model", str(error)) from error


def _view(card: ModelCard, jobs: JobManager, data_folder: Path) -> ModelView:
    work = jobs.work()
    standard = load_stages().waypoint_reward_version
    saved = datetime.fromtimestamp(policy_file(card.model_id, data_folder).stat().st_mtime)
    return ModelView(
        card=card,
        date=card.saved_at or saved.isoformat(timespec="seconds"),
        reward_version=card.reward_versions["waypoints" if card.task == "waypoints" else "hold"],
        needs_evaluation=not any(
            (e.seeds, e.stage, e.reward_version) == ("validation", JUDGED_ON, standard)
            for e in card.evaluations
        ),
        evaluating=work is not None and (work.kind, work.name) == ("evaluation", card.model_id),
        evaluation_error=jobs.errors.get(card.model_id),
    )

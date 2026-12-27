"""List, read and evaluate trained models. In the event loop, so one request at a time."""

from pathlib import Path

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.managers import JobManager
from aircraft.api.state import DataFolder, IdInPath, Jobs
from aircraft.contracts.api import ModelView
from aircraft.contracts.training import ModelCard
from aircraft.evaluation.registry import list_cards, read_card

router = APIRouter(prefix="/api/models", tags=["models"])

EVALUATION_PROCESSES = 4


@router.get("")
async def list_models(data: DataFolder, jobs: Jobs) -> list[ModelView]:
    jobs.look()
    return [_view(card, jobs) for card in list_cards(data)]


@router.get("/{model_id}")
async def read_model(model_id: IdInPath, data: DataFolder, jobs: Jobs) -> ModelView:
    jobs.look()
    return _view(_find(model_id, data), jobs)


@router.post("/{model_id}/evaluate", status_code=202)
async def evaluate_model(model_id: IdInPath, data: DataFolder, jobs: Jobs) -> ModelView:
    """Fly the 100 validation courses. The result appears in the model's card after some minutes."""
    card = _find(model_id, data)
    jobs.evaluate(model_id, EVALUATION_PROCESSES)
    return _view(card, jobs)


def _find(model_id: str, data_folder: Path) -> ModelCard:
    try:
        return read_card(model_id, data_folder)
    except ValueError as error:
        raise ApiError(404, "unknown_model", str(error)) from error


def _view(card: ModelCard, jobs: JobManager) -> ModelView:
    return ModelView(
        card=card,
        evaluating=jobs.evaluating == card.model_id,
        evaluation_error=jobs.evaluation_errors.get(card.model_id),
    )

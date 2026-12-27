"""Compare pilots, and see how far the present evaluation or comparison is."""

from datetime import datetime

from fastapi import APIRouter

from aircraft.api.errors import ApiError
from aircraft.api.routes.models import PROCESSES
from aircraft.api.state import DataFolder, IdInPath, Jobs
from aircraft.contracts.api import ComparisonRequest, Work
from aircraft.contracts.comparison import Comparison
from aircraft.evaluation.comparison import list_comparisons, read_comparison
from aircraft.evaluation.registry import read_card
from aircraft.rl.reward import load_waypoint_reward

router = APIRouter(prefix="/api", tags=["comparisons"])

RULE_PILOTS = ("rules", "tuned_rules")


@router.get("/work")
async def read_work(jobs: Jobs) -> Work | None:
    return jobs.work()


@router.get("/comparisons")
async def comparisons(data: DataFolder) -> list[Comparison]:
    return list_comparisons(data)


@router.get("/comparisons/{comparison_id}")
async def comparison(comparison_id: IdInPath, data: DataFolder, jobs: Jobs) -> Comparison:
    jobs.look()
    if comparison_id in jobs.errors:
        raise ApiError(500, "failed", jobs.errors[comparison_id])
    try:
        return read_comparison(comparison_id, data)
    except ValueError as error:
        raise ApiError(404, "unknown_comparison", str(error)) from error


@router.post("/comparisons", status_code=202)
async def start_comparison(request: ComparisonRequest, data: DataFolder, jobs: Jobs) -> Work:
    if len(set(request.pilots)) < len(request.pilots):
        raise ApiError(422, "invalid_request", "Choose every pilot only once", "pilots")
    for index, pilot in enumerate(request.pilots):
        if pilot in RULE_PILOTS:
            continue
        try:
            read_card(pilot, data)
        except ValueError as error:
            raise ApiError(422, "unknown_model", str(error), f"pilots[{index}]") from error
    try:
        load_waypoint_reward(request.reward_version, data)
    except ValueError as error:
        raise ApiError(422, "invalid_request", str(error), "reward_version") from error
    comparison_id = f"{datetime.now():%Y%m%d-%H%M%S}"
    await jobs.let_it_end()
    jobs.compare(comparison_id, request, PROCESSES)
    total = len(request.pilots) * request.scenarios
    return Work(kind="comparison", name=comparison_id, done=0, total=total, seconds=0)

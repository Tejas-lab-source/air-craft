"""Compares pilots for page 4. It always uses validation seeds: the caller cannot choose others."""

import statistics
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from aircraft.contracts.comparison import Comparison, PairResult, PilotResult
from aircraft.evaluation.compare import bootstrap, completion_rate, crash_rate, differences
from aircraft.evaluation.registry import BASELINE, Counted, fly_pilots
from aircraft.rl.episode import Summary
from aircraft.rl.reward import load_waypoint_reward
from aircraft.rl.tasks import VALIDATION_SEEDS
from aircraft.storage.files import (
    DATA_FOLDER,
    comparison_ids,
    comparison_path,
    create_only,
)


def compare(
    comparison_id: str,
    pilots: Sequence[str],
    stage: str,
    reward_version: int,
    scenarios: int,
    processes: int,
    data_folder: Path = DATA_FOLDER,
    report_progress: Callable[[int, int], None] | None = None,
) -> Comparison:
    """Every pilot flies the same scenarios and is scored with the same reward."""
    seeds = VALIDATION_SEEDS[:scenarios]
    counter = Counted(len(pilots) * len(seeds), report_progress)
    reward = load_waypoint_reward(reward_version, data_folder)
    results, _ = fly_pilots(pilots, stage, seeds, processes, data_folder, reward, counter.add)
    # The rules pilot is the natural reference: it is what a model has to beat.
    reference = BASELINE if BASELINE in pilots else pilots[0]
    comparison = Comparison(
        version=1,
        comparison_id=comparison_id,
        created=datetime.now().isoformat(timespec="seconds"),
        stage=stage,
        reward_version=reward_version,
        first_seed=seeds[0],
        scenarios=len(seeds),
        reference=reference,
        pilots=tuple(_result(name, results[name]) for name in pilots),
        pairs=tuple(
            _pair(name, results[name], results[reference]) for name in pilots if name != reference
        ),
    )
    create_only(comparison_path(comparison_id, data_folder), comparison.model_dump_json(indent=1))
    return comparison


def list_comparisons(data_folder: Path = DATA_FOLDER) -> list[Comparison]:
    return [read_comparison(name, data_folder) for name in comparison_ids(data_folder)]


def read_comparison(comparison_id: str, data_folder: Path = DATA_FOLDER) -> Comparison:
    path = comparison_path(comparison_id, data_folder)
    if not path.is_file():
        raise ValueError(f"There is no comparison {comparison_id!r}")
    return Comparison.model_validate_json(path.read_text(encoding="utf-8"))


def _result(name: str, flights: Sequence[Summary]) -> PilotResult:
    rewards = [flight.reward for flight in flights]
    return PilotResult(
        pilot=name,
        score=statistics.mean(rewards),
        spread=statistics.pstdev(rewards),
        worst=min(rewards),
        completed=completion_rate(flights),
        crash_rate=crash_rate(flights),
        time_s=statistics.mean(flight.time_s for flight in flights),
        fuel_kg=statistics.mean(flight.fuel_used_kg for flight in flights),
        honest_fuel_kg=statistics.mean(flight.fuel_needed_kg for flight in flights),
        throttle_travel=statistics.mean(flight.throttle_travel for flight in flights),
        rewards=tuple(rewards),
    )


def _pair(name: str, flights: Sequence[Summary], reference: Sequence[Summary]) -> PairResult:
    values = differences(flights, reference)
    better = sum(value > 0 for value in values)
    return PairResult(pilot=name, difference=bootstrap(values), better_on=better)

"""The model registry: which models exist, how good they are, and which one is accepted.

Each model is a folder in data/models with its network and a card, model.json.
"""

import statistics
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from aircraft.contracts.training import Decision, Evaluation, ModelCard
from aircraft.evaluation.compare import decide
from aircraft.evaluation.report import Results, write_report
from aircraft.evaluation.score import check_gate, fly_all
from aircraft.recording.recorder import git_commit
from aircraft.rl.episode import Summary
from aircraft.rl.reward import WaypointReward
from aircraft.rl.tasks import VALIDATION_SEEDS, load_stages
from aircraft.storage.files import (
    DATA_FOLDER,
    model_folder,
    model_ids,
    policy_file,
    replace_text,
    report_folder,
)

# PROJECT.md section 16.1. Used once for an accepted model, and nowhere else in the project.
FINAL_TEST_SEEDS = range(2_000_000, 2_000_100)
BASELINE = "tuned_rules"

SeedSet = Literal["validation", "final_test"]


def read_card(model_id: str, data_folder: Path = DATA_FOLDER) -> ModelCard:
    path = model_folder(model_id, data_folder) / "model.json"
    if not path.is_file():
        raise ValueError(f"There is no model {model_id!r}")
    return ModelCard.model_validate_json(path.read_text(encoding="utf-8"))


def write_card(card: ModelCard, data_folder: Path = DATA_FOLDER) -> None:
    path = model_folder(card.model_id, data_folder) / "model.json"
    replace_text(path, card.model_dump_json(indent=1))


def list_cards(data_folder: Path = DATA_FOLDER) -> list[ModelCard]:
    return [read_card(model_id, data_folder) for model_id in model_ids(data_folder)]


def best_accepted(stage: str, data_folder: Path = DATA_FOLDER) -> ModelCard | None:
    """The accepted model with the highest validation score in this stage."""
    scores = {
        card.model_id: (evaluation.score, card)
        for card in list_cards(data_folder)
        if card.status == "accepted"
        for evaluation in card.evaluations
        if evaluation.seeds == "validation" and evaluation.stage == stage
    }
    return max(scores.values(), key=lambda pair: pair[0])[1] if scores else None


def fly_pilots(
    names: Sequence[str],
    stage: str,
    seeds: Sequence[int],
    processes: int,
    data_folder: Path = DATA_FOLDER,
    reward: WaypointReward | None = None,
    on_flight: Callable[[], None] | None = None,
) -> tuple[Results, dict[str, str]]:
    """Every pilot on the same seeds, with the same reward version."""
    policies = {name: policy_of(name, data_folder) for name in names}
    afterburner = load_stages().afterburner
    results: dict[str, Sequence[Summary]] = {}
    for name, policy in policies.items():
        print(f"Flying {name}: {len(seeds)} scenarios", flush=True)
        results[name] = fly_all(stage, policy, seeds, afterburner, processes, reward, on_flight)
    return results, policies


class Counted:
    """Counts flights and tells how many are done."""

    def __init__(self, total: int, report: Callable[[int, int], None] | None) -> None:
        self._done, self._total, self._report = 0, total, report
        if report is not None:
            report(0, total)

    def add(self) -> None:
        self._done += 1
        if self._report is not None:
            self._report(self._done, self._total)


def policy_of(name: str, data_folder: Path = DATA_FOLDER) -> str:
    """A model ID, or one of the rule-based pilots."""
    if name in ("rules", "tuned_rules", "random") or name.startswith("rules@"):
        return name
    return str(policy_file(name, data_folder))


def evaluate(
    model_id: str,
    stage: str,
    seed_set: SeedSet,
    processes: int,
    data_folder: Path = DATA_FOLDER,
    report_progress: Callable[[int, int], None] | None = None,
) -> Evaluation:
    """Compare a model with the baselines on 100 seeds, and write the result into its card."""
    card = read_card(model_id, data_folder)
    if seed_set == "final_test":
        _check_final_test(card)
    baselines = [BASELINE]
    accepted = best_accepted(stage, data_folder)
    if seed_set == "validation" and accepted is not None and accepted.model_id != model_id:
        baselines.append(accepted.model_id)

    seeds = VALIDATION_SEEDS if seed_set == "validation" else FINAL_TEST_SEEDS
    names = [model_id, *baselines]
    counter = Counted(len(names) * len(seeds), report_progress)
    results, policies = fly_pilots(
        names, stage, seeds, processes, data_folder, on_flight=counter.add
    )
    decisions = [decide(results[model_id], results[name], name) for name in baselines]
    version = load_stages().waypoint_reward_version
    name = f"{model_id}_stage{stage}_{seed_set}"
    write_report(
        report_folder(name, data_folder),
        f"{model_id} against {', '.join(baselines)}: {seed_set.replace('_', ' ')} seeds",
        stage,
        version,
        results,
        describe_decisions(decisions),
        policies,
    )
    gate = check_gate(stage, results[model_id], results[BASELINE])
    evaluation = Evaluation(
        seeds=seed_set,
        stage=stage,
        reward_version=version,
        git_commit=git_commit(),
        gate=gate.text,
        gate_passed=gate.passed,
        score=_mean(results, model_id),
        baseline_scores={name: _mean(results, name) for name in baselines},
        decisions=tuple(decisions),
        report=name,
        honest_fuel_kg=statistics.mean(s.fuel_needed_kg for s in results[model_id]),
        throttle_travel=statistics.mean(s.throttle_travel for s in results[model_id]),
    )
    kept = [old for old in card.evaluations if (old.seeds, old.stage) != (seed_set, stage)]
    write_card(card.model_copy(update={"evaluations": (*kept, evaluation)}), data_folder)
    return evaluation


def settle(model_id: str, stage: str, data_folder: Path = DATA_FOLDER) -> ModelCard:
    """Accept or reject a model, using only its evaluation on the validation seeds."""
    card = read_card(model_id, data_folder)
    evaluation = next(
        (e for e in card.evaluations if (e.seeds, e.stage) == ("validation", stage)), None
    )
    if evaluation is None:
        raise ValueError(f"Evaluate {model_id!r} on stage {stage} first")
    standard = load_stages().waypoint_reward_version
    if evaluation.reward_version != standard:
        raise ValueError(
            f"The evaluation of {model_id!r} used reward version {evaluation.reward_version}. "
            f"Models are judged with version {standard} now, so evaluate it again"
        )
    accepted = all(decision.accepted for decision in evaluation.decisions)
    card = card.model_copy(update={"status": "accepted" if accepted else "rejected"})
    write_card(card, data_folder)
    return card


def describe_decisions(decisions: Sequence[Decision]) -> list[str]:
    lines = []
    for decision in decisions:
        answer = "ACCEPTED" if decision.accepted else "NOT ACCEPTED"
        lines += [f"Against {decision.baseline}: **{answer}**", ""]
        lines += [f"- {reason}" for reason in decision.reasons] + [""]
    return lines


def _check_final_test(card: ModelCard) -> None:
    if card.status != "accepted":
        raise ValueError(f"{card.model_id!r} is not accepted, so the final test stays closed")
    if any(evaluation.seeds == "final_test" for evaluation in card.evaluations):
        raise ValueError(f"{card.model_id!r} has had its final test already. It counts only once")


def _mean(results: Results, name: str) -> float:
    return sum(summary.reward for summary in results[name]) / len(results[name])

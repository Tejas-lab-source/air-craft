"""Paired comparison, the decision of section 16.3, the registry and the reports."""

import json
import statistics
from pathlib import Path
from typing import Any

import pytest

from aircraft.contracts.training import Evaluation, ModelCard, TrainingJob
from aircraft.evaluation import registry
from aircraft.evaluation.compare import (
    METRICS,
    bootstrap,
    completion_rate,
    crash_rate,
    decide,
    differences,
    metric_row,
)
from aircraft.evaluation.report import write_report
from aircraft.evaluation.score import fly_all
from aircraft.rl.episode import Summary
from aircraft.rl.jobs import load_training_config
from aircraft.rl.tasks import TRAINING_SEEDS, VALIDATION_SEEDS
from aircraft.storage.files import model_folder, report_files
from tests.test_env import summary


def flights(rewards: list[float], **changes: Any) -> list[Summary]:  # noqa: ANN401
    values = {"reason": "all_finished", "waypoints_reached": 5} | changes
    return [summary(seed=seed, reward=reward, **values) for seed, reward in enumerate(rewards)]


EVEN = [100.0 + number % 5 for number in range(100)]
BASE = flights(EVEN)


# The numbers


def test_bootstrap_interval_against_the_formula() -> None:
    """For 100 values, theory gives mean +- 1.96 * spread / 10."""
    values = [(-1) ** number * (number % 10) / 3 + 0.4 for number in range(100)]
    interval = bootstrap(values)
    half = 1.96 * statistics.pstdev(values) / 10
    assert interval.mean == pytest.approx(statistics.mean(values))
    assert interval.low == pytest.approx(interval.mean - half, abs=0.03)
    assert interval.high == pytest.approx(interval.mean + half, abs=0.03)
    assert bootstrap(values) == interval  # always the same answer for the same data


def test_only_the_same_scenarios_can_be_compared() -> None:
    better = flights([reward + 1 for reward in EVEN])
    assert differences(better, BASE) == [1] * 100
    with pytest.raises(ValueError, match="same seeds"):
        differences(better[::-1], BASE)


def test_rates_and_metrics() -> None:
    mixed = [
        summary(reason="crashed", time_s=10),
        summary(reason="left_map", time_s=20),
        summary(reason="all_finished", time_s=30),
        summary(reason="time_limit", time_s=40),
    ]
    assert crash_rate(mixed) == 0.25
    assert completion_rate(mixed) == 0.25
    rows = {metric[0]: metric_row(metric, mixed) for metric in METRICS}
    assert rows["Time (s)"] == "25.0 (11.2), 40.0"
    assert rows["Closest distance to the other jet (m)"] == "-"


# The decision


def test_a_clearly_better_model_is_accepted() -> None:
    decision = decide(flights([reward + 1 for reward in EVEN]), BASE, "tuned_rules")
    assert decision.accepted
    assert all(reason.startswith("yes") for reason in decision.reasons)


def test_better_only_by_chance_is_not_enough() -> None:
    """The mean is higher, but the interval includes zero."""
    noisy = [reward + (3 if number % 2 else -2.8) for number, reward in enumerate(EVEN)]
    decision = decide(flights(noisy), BASE, "tuned_rules")
    assert decision.score_difference.mean > 0
    assert decision.score_difference.low < 0
    assert not decision.accepted


def test_equal_is_not_enough() -> None:
    assert not decide(BASE, BASE, "tuned_rules").accepted


@pytest.mark.parametrize(
    ("reason", "broken_rule"), [("crashed", "crash rate"), ("time_limit", "completion rate")]
)
def test_a_high_score_does_not_excuse_a_failure(reason: str, broken_rule: str) -> None:
    better = flights([reward + 10 for reward in EVEN])
    better[7] = summary(seed=7, reward=200, reason=reason)
    decision = decide(better, BASE, "tuned_rules")
    assert not decision.accepted
    assert any(text.startswith(f"NO: {broken_rule}") for text in decision.reasons)


# The registry, with invented flights


def make_card(model_id: str) -> ModelCard:
    job = TrainingJob(
        version=1,
        job_id=model_id,
        stage="3",
        parent_model=None,
        seed=0,
        note="",
        config=load_training_config(),
        status="finished",
        git_commit=None,
        libraries={},
    )
    return ModelCard(
        version=1,
        model_id=model_id,
        task="waypoints",
        stage="3",
        parent_model=None,
        observation_version=1,
        action_version=1,
        reward_versions={},
        afterburner=False,
        training=job,
        steps=1,
        gate="",
        gate_passed=True,
        status="candidate",
    )


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Three models whose scores are better, much better and worse than the baseline."""
    extra = {"good": 1.0, "best": 2.0, "bad": -1.0}
    for model_id in extra:
        folder = model_folder(model_id, tmp_path)
        folder.mkdir(parents=True)
        (folder / "policy.zip").write_bytes(b"")
        registry.write_card(make_card(model_id), tmp_path)

    def invented(_: str, policy: str, seeds: range, *__: object) -> list[Summary]:
        points = extra.get(Path(policy).parent.name, 0.0)
        values = {"reason": "all_finished", "waypoints_reached": 5}
        return [summary(seed=s, reward=100 + s % 5 + points, **values) for s in seeds]

    monkeypatch.setattr(registry, "fly_all", invented)
    monkeypatch.setattr(registry, "write_report", lambda *_: None)
    return tmp_path


def test_accept_and_reject(data: Path) -> None:
    with pytest.raises(ValueError, match="Evaluate 'good' on stage 3 first"):
        registry.settle("good", "3", data)
    for model_id, status in (("good", "accepted"), ("bad", "rejected")):
        result = registry.evaluate(model_id, "3", "validation", 1, data)
        assert registry.read_card(model_id, data).status == "candidate"  # not decided yet
        assert result.gate_passed == (status == "accepted")
        assert registry.settle(model_id, "3", data).status == status


def test_a_later_model_must_also_beat_the_best_accepted_one(data: Path) -> None:
    registry.evaluate("best", "3", "validation", 1, data)
    registry.settle("best", "3", data)
    result = registry.evaluate("good", "3", "validation", 1, data)
    assert [(d.baseline, d.accepted) for d in result.decisions] == [
        ("tuned_rules", True),
        ("best", False),
    ]
    assert registry.settle("good", "3", data).status == "rejected"


def test_the_final_test_is_only_for_accepted_models_and_only_once(data: Path) -> None:
    with pytest.raises(ValueError, match="final test stays closed"):
        registry.evaluate("good", "3", "final_test", 1, data)
    registry.evaluate("good", "3", "validation", 1, data)
    registry.settle("good", "3", data)
    result = registry.evaluate("good", "3", "final_test", 1, data)
    assert result.seeds == "final_test"
    with pytest.raises(ValueError, match="counts only once"):
        registry.evaluate("good", "3", "final_test", 1, data)
    # The decision still comes from the validation seeds.
    assert len(registry.read_card("good", data).evaluations) == 2


def test_seed_sets_never_overlap() -> None:
    final = registry.FINAL_TEST_SEEDS
    assert (final[0], final[-1], len(final)) == (2_000_000, 2_000_099, 100)
    assert not set(final) & set(VALIDATION_SEEDS)
    assert TRAINING_SEEDS.stop <= VALIDATION_SEEDS.start


def test_cards_from_milestone_6_still_open(data: Path) -> None:
    path = model_folder("good", data) / "model.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    del old["evaluations"]
    path.write_text(json.dumps(old), encoding="utf-8")
    assert registry.read_card("good", data).evaluations == ()
    assert [card.model_id for card in registry.list_cards(data)] == ["bad", "best", "good"]
    with pytest.raises(ValueError, match="no model 'ghost'"):
        registry.read_card("ghost", data)


def test_evaluation_can_be_saved_and_read(data: Path) -> None:
    result = registry.evaluate("good", "3", "validation", 1, data)
    assert Evaluation.model_validate_json(result.model_dump_json()) == result
    assert registry.read_card("good", data).evaluations == (result,)


# The report, with real flights


@pytest.mark.slow
def test_report_with_tables_plots_and_raw_results(tmp_path: Path) -> None:
    seeds = VALIDATION_SEEDS[:3]
    policies = {name: name for name in ("rules@270", "tuned_rules")}
    results = {name: fly_all("3", name, seeds, False, 3) for name in policies}
    files = report_files("test", tmp_path)
    path = write_report(files, "Test", "3", 2, results, ["A decision"], policies)
    assert path == files.text
    text = path.read_text(encoding="utf-8")
    for expected in ("| Total reward |", "A decision", "| Wind |", "| tuned_rules | ", "of 3 |"):
        assert expected in text
    for picture in (files.differences, files.flight):
        assert picture.name in text
        assert picture.read_bytes().startswith(b"\x89PNG")
    raw = json.loads(files.results.read_text(encoding="utf-8"))
    assert [flight["seed"] for flight in raw["tuned_rules"]] == list(seeds)

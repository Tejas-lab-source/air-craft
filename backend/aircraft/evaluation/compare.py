"""Compares two pilots on the same scenarios and decides whether a model is accepted.

Both fly the same seeds, so the differences between scenarios cancel out: only the difference on
each scenario counts (PROJECT.md section 16).
"""

import random
import statistics
from collections.abc import Callable, Sequence

from aircraft.contracts.training import Decision, Interval
from aircraft.rl.episode import Summary

BOOTSTRAP_ROUNDS = 10_000
CRASHES = ("crashed", "collision")


def bootstrap(differences: Sequence[float]) -> Interval:
    """How sure is the mean? Draw the scenarios again and again, and see how the mean moves.

    The random numbers are fixed, so the same results always give the same interval.
    """
    rng = random.Random(0)
    count = len(differences)
    means = sorted(sum(rng.choices(differences, k=count)) / count for _ in range(BOOTSTRAP_ROUNDS))
    return Interval(
        mean=sum(differences) / count,
        low=means[int(0.025 * BOOTSTRAP_ROUNDS)],
        high=means[int(0.975 * BOOTSTRAP_ROUNDS) - 1],
    )


def differences(
    candidate: Sequence[Summary],
    baseline: Sequence[Summary],
    value: Callable[[Summary], float] = lambda summary: summary.reward,
) -> list[float]:
    """Candidate minus baseline, scenario by scenario."""
    if [summary.seed for summary in candidate] != [summary.seed for summary in baseline]:
        raise ValueError("Both pilots must fly the same seeds in the same order")
    return [value(ours) - value(theirs) for ours, theirs in zip(candidate, baseline, strict=True)]


def crash_rate(summaries: Sequence[Summary]) -> float:
    return sum(summary.reason in CRASHES for summary in summaries) / len(summaries)


def completion_rate(summaries: Sequence[Summary]) -> float:
    return sum(summary.reason == "all_finished" for summary in summaries) / len(summaries)


def decide(
    candidate: Sequence[Summary], baseline: Sequence[Summary], baseline_name: str
) -> Decision:
    """The three rules of section 16.3. All of them must hold."""
    interval = bootstrap(differences(candidate, baseline))
    crashes = crash_rate(candidate), crash_rate(baseline)
    completed = completion_rate(candidate), completion_rate(baseline)
    checks = (
        (
            crashes[0] <= crashes[1],
            f"crash rate {crashes[0]:.1%}, baseline {crashes[1]:.1%}: must not be higher",
        ),
        (
            completed[0] >= completed[1],
            f"completion rate {completed[0]:.1%}, baseline {completed[1]:.1%}: must not be lower",
        ),
        (
            interval.mean > 0 and interval.low > 0,
            f"score difference {interval.mean:+.2f}, 95% interval {interval.low:+.2f} to "
            f"{interval.high:+.2f}: must be above zero",
        ),
    )
    return Decision(
        baseline=baseline_name,
        accepted=all(good for good, _ in checks),
        reasons=tuple(f"{'yes' if good else 'NO'}: {text}" for good, text in checks),
        score_difference=interval,
    )


# Name, value, digits, and whether the worst case is the largest value.
Metric = tuple[str, Callable[[Summary], float | None], int, bool]
METRICS: tuple[Metric, ...] = (
    ("Total reward", lambda s: s.reward, 1, False),
    ("Reward with honest fuel", lambda s: s.honest_reward, 1, False),
    ("Waypoints reached", lambda s: s.waypoints_reached, 2, False),
    ("Time (s)", lambda s: s.time_s, 1, True),
    ("Fuel (kg)", lambda s: s.fuel_used_kg, 1, True),
    ("Honest fuel (kg)", lambda s: s.fuel_needed_kg, 1, True),
    ("Limit violations (decisions)", lambda s: s.limit_decisions, 2, True),
    ("Action roughness (x 1000)", lambda s: s.roughness * 1000, 2, True),
    ("Throttle travel (per second)", lambda s: s.throttle_travel, 3, True),
    ("Speed (m/s)", lambda s: s.speed_mps, 0, False),
    ("Speed in climbs (m/s)", lambda s: s.speed_climbing_mps, 0, False),
    ("Speed in descents (m/s)", lambda s: s.speed_descending_mps, 0, False),
    ("Closest distance to the other jet (m)", lambda s: s.closest_distance_m, 0, False),
)


def metric_row(metric: Metric, summaries: Sequence[Summary]) -> str:
    """ "mean (spread), worst" for one pilot, or a dash when it does not apply."""
    _, value, digits, large_is_worst = metric
    values = [number for summary in summaries if (number := value(summary)) is not None]
    if not values:
        return "-"
    worst = max(values) if large_is_worst else min(values)
    mean, spread = statistics.mean(values), statistics.pstdev(values)
    return f"{mean:.{digits}f} ({spread:.{digits}f}), {worst:.{digits}f}"

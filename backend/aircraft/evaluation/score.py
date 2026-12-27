"""Flies scored episodes on validation seeds and checks the gates of the training stages."""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from multiprocessing import get_context

from aircraft.rl.episode import Episode, Summary
from aircraft.rl.policies import make_policy
from aircraft.rl.reward import load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import load_stages, make_task
from aircraft.scenarios.generator import load_generator_config

# PROJECT.md section 15.2. Not in a config file: a gate is not for tuning.
STAGE_1_ON_TARGET = 0.95
STAGE_2_WAYPOINTS = 0.95


@dataclass(frozen=True, slots=True)
class Flight:
    """One episode to fly. Plain values, so it can be sent to another process."""

    stage: str
    seed: int
    policy: str
    afterburner: bool


def fly(flight: Flight) -> Summary:
    config = load_stages()
    task = make_task(config.stages[flight.stage], flight.seed, load_generator_config(), config.hold)
    episode = Episode(
        task, flight.seed, flight.afterburner, load_waypoint_reward(), load_hold_reward()
    )
    choose = make_policy(flight.policy, flight.seed)
    while episode.end_reason is None:
        episode.fly(*choose(episode.observe()))
    return episode.summary()


def fly_all(
    stage: str, policy: str, seeds: Sequence[int], afterburner: bool, processes: int
) -> list[Summary]:
    """Every seed once, in order. "spawn" starts processes the same way on Linux and Windows."""
    flights = [Flight(stage, seed, policy, afterburner) for seed in seeds]
    with get_context("spawn").Pool(processes) as pool:
        return pool.map(fly, flights, chunksize=max(1, len(flights) // (4 * processes)))


@dataclass(frozen=True, slots=True)
class Gate:
    passed: bool
    share: float
    text: str


def check_gate(stage: str, summaries: Sequence[Summary]) -> Gate:
    """The gate of stage 1 or 2. Every failed flight counts, not only a crash into the sea."""
    failures = sum(summary.failed for summary in summaries)
    if load_stages().stages[stage].task == "hold":
        name, share, needed = "on target in the last 30 s", _on_target(summaries), STAGE_1_ON_TARGET
    else:
        name, share, needed = "waypoints reached", _waypoints(summaries), STAGE_2_WAYPOINTS
    passed = share >= needed and failures == 0
    return Gate(
        passed,
        share,
        f"{'PASSED' if passed else 'NOT PASSED'}: {name} {share:.1%} (needed {needed:.0%}), "
        f"failed flights {failures} of {len(summaries)} (needed 0)",
    )


def describe(summaries: Sequence[Summary]) -> str:
    """The results as text, with the spread and the worst case."""
    count = len(summaries)
    rewards = [summary.reward for summary in summaries]
    lines = [
        f"Reward per flight: mean {statistics.mean(rewards):.1f}, spread "
        f"{statistics.pstdev(rewards):.1f}, worst {min(rewards):.1f}, best {max(rewards):.1f}",
        "Parts (mean): "
        + ", ".join(
            f"{name} {sum(s.parts[name] for s in summaries) / count:.1f}"
            for name in summaries[0].parts
        ),
    ]
    reasons = sorted({summary.reason for summary in summaries})
    lines.append(
        "Endings: " + ", ".join(f"{r} {sum(s.reason == r for s in summaries)}" for r in reasons)
    )
    if summaries[0].on_target or "height" in summaries[0].parts:
        lines.append(f"On target in the last 30 s: {_on_target(summaries):.1%}")
    else:
        lines.append(f"Waypoints reached: {_waypoints(summaries):.1%}")
    lines.append(
        f"Time: mean {statistics.mean(s.time_s for s in summaries):.1f} s. "
        f"Fuel: mean {statistics.mean(s.fuel_used_kg for s in summaries):.1f} kg"
    )
    return "\n".join(lines)


def _on_target(summaries: Sequence[Summary]) -> float:
    return sum(summary.on_target for summary in summaries) / len(summaries)


def _waypoints(summaries: Sequence[Summary]) -> float:
    reached = sum(summary.waypoints_reached for summary in summaries)
    return reached / sum(summary.waypoints_total for summary in summaries)

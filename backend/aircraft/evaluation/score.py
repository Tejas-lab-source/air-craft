"""Flies scored episodes on validation seeds and checks the gates of the training stages."""

import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from multiprocessing import get_context

from aircraft.rl.episode import Episode, Summary
from aircraft.rl.policies import Policy, make_policy
from aircraft.rl.reward import WaypointReward, load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import load_stages, make_task
from aircraft.scenarios.generator import load_generator_config
from aircraft.simulation.children import watch_parent
from aircraft.simulation.jsbsim_engine import AircraftState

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
    reward: WaypointReward
    """The whole reward and not its number, so other processes need not look for it."""


def standard_reward() -> WaypointReward:
    """The version that decides about models, whatever they were trained with."""
    return load_waypoint_reward(load_stages().waypoint_reward_version)


def fly(flight: Flight) -> Summary:
    episode, choose = _begin(flight)
    while episode.end_reason is None:
        episode.fly(*choose(episode.observe()))
    return episode.summary()


def fly_track(stage: str, seed: int, policy: str) -> list[AircraftState]:
    """The states of one flight, 10 a second, to look at it."""
    config = load_stages()
    episode, choose = _begin(Flight(stage, seed, policy, config.afterburner, standard_reward()))
    states = [episode.state]
    while episode.end_reason is None:
        episode.fly(*choose(episode.observe()))
        states.append(episode.state)
    return states


def _begin(flight: Flight) -> tuple[Episode, Policy]:
    config = load_stages()
    task = make_task(config.stages[flight.stage], flight.seed, load_generator_config(), config.hold)
    episode = Episode(
        task,
        flight.seed,
        flight.afterburner,
        flight.reward,
        load_hold_reward(),
    )
    return episode, make_policy(flight.policy, flight.seed)


def fly_all(
    stage: str,
    policy: str,
    seeds: Sequence[int],
    afterburner: bool,
    processes: int,
    reward: WaypointReward | None = None,
    on_flight: Callable[[], None] | None = None,
) -> list[Summary]:
    """Every seed once, in order. "spawn" starts processes the same way on Linux and Windows.

    `on_flight` is called after every flight, to show the progress."""
    flights = [
        Flight(stage, seed, policy, afterburner, reward or standard_reward()) for seed in seeds
    ]
    with get_context("spawn").Pool(processes, initializer=watch_parent) as pool:
        summaries = []
        for summary in pool.imap(fly, flights):
            summaries.append(summary)
            if on_flight is not None:
                on_flight()
        return summaries


@dataclass(frozen=True, slots=True)
class Gate:
    passed: bool
    share: float
    text: str


def check_gate(
    stage: str, summaries: Sequence[Summary], tuned_rules: Sequence[Summary] | None = None
) -> Gate:
    """The gate of a stage. Every failed flight counts, not only a crash into the sea.

    Stage 3 also needs the results of the tuned rules pilot on the same seeds.
    """
    failures = sum(summary.failed for summary in summaries)
    if load_stages().stages[stage].task == "hold":
        name, share, needed = "on target in the last 30 s", _on_target(summaries), STAGE_1_ON_TARGET
    else:
        name, share, needed = "waypoints reached", _waypoints(summaries), STAGE_2_WAYPOINTS
    passed = share >= needed and failures == 0
    score = ""
    if stage == "3" and tuned_rules is not None:
        ours = statistics.mean(summary.reward for summary in summaries)
        theirs = statistics.mean(summary.reward for summary in tuned_rules)
        passed = passed and ours >= theirs
        score = f", score {ours:.2f} (tuned rules pilot {theirs:.2f}, must not be lower)"
    return Gate(
        passed,
        share,
        f"{'PASSED' if passed else 'NOT PASSED'}: {name} {share:.1%} (needed {needed:.0%}), "
        f"failed flights {failures} of {len(summaries)} (needed 0){score}",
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

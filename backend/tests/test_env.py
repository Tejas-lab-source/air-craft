"""The training environment, the action format and the stages."""

import dataclasses
import warnings
from typing import Any

import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from aircraft.contracts.scenario import Scenario
from aircraft.control.flight_controller import Target, load_config
from aircraft.evaluation.score import Flight, check_gate, fly, fly_all
from aircraft.rl import env as env_module
from aircraft.rl.action import to_action, to_target
from aircraft.rl.env import FlightEnv
from aircraft.rl.episode import Episode, Summary
from aircraft.rl.observation import Action
from aircraft.rl.reward import load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import TRAINING_SEEDS, VALIDATION_SEEDS, Task, load_stages, make_task
from aircraft.scenarios.generator import load_generator_config
from aircraft.simulation.geo import shortest_turn
from tests.races import CENTRE, at, race, start, waypoint
from tests.test_sensors import place

LIMITS = load_config()
CONFIG = load_stages()
GENERATOR = load_generator_config()
STILL: Action = (0.0, 0.0, 0.0)


def episode(scenario: Scenario, hold: Target | None = None) -> Episode:
    return Episode(Task(scenario, hold), 1, False, load_waypoint_reward(1), load_hold_reward())


# Actions


def test_action_changes_the_current_state() -> None:
    own = place(CENTRE, alt_m=7000, heading_deg=350, speed_mps=250)
    assert to_target((0.5, 1, -0.2), own, LIMITS) == Target(7500, 20, 240)
    assert to_target((0, 0, 0), own, LIMITS) == Target(7000, 350, 250)
    assert to_target((9, -9, 9), own, LIMITS) == Target(8000, 320, 300)  # cut to 1


def test_action_stays_inside_the_envelope() -> None:
    high = place(CENTRE, alt_m=11_800, speed_mps=340)
    low = place(CENTRE, alt_m=1200, speed_mps=160)
    assert to_target((1, 0, 1), high, LIMITS) == Target(12_000, 90, 350)
    assert to_target((-1, 0, -1), low, LIMITS) == Target(1000, 90, 150)


def test_action_and_target_are_opposites() -> None:
    own = place(CENTRE, heading_deg=5, speed_mps=250)
    target = Target(6600, 350, 270)
    assert to_action(target, own) == pytest.approx((-0.4, -0.5, 0.4))
    back = to_target(to_action(target, own), own, LIMITS)
    assert (back.alt_m, back.heading_deg, back.speed_mps) == pytest.approx((6600, 350, 270))
    assert to_action(Target(12_000, 180, 350), own) == (1, 1, 1)  # too far for one decision


# The Gymnasium interface


@pytest.mark.parametrize("stage", ["1", "2"])
def test_gymnasium_accepts_the_environment(stage: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        check_env(FlightEnv(stage), skip_render_check=True)


def test_one_step_is_one_decision() -> None:
    env = FlightEnv("1")
    env.reset(seed=1)
    for _ in range(10):
        env.step(np.zeros(3, np.float32))
    assert env._episode is not None
    assert env._episode.state.sim_time_s == pytest.approx(1)


def test_the_observation_shows_the_last_action() -> None:
    env = FlightEnv("1")
    first, _ = env.reset(seed=1)
    assert first[22:25].tolist() == [0, 0, 0]
    second, *_ = env.step(np.array([0.1, -0.2, 0.3], np.float32))
    assert second[22:25].tolist() == pytest.approx([0.1, -0.2, 0.3])


def test_scenarios_come_from_the_training_seeds_and_repeat() -> None:
    env = FlightEnv("1")
    seeds = [env.reset(seed=5)[1]["scenario_seed"]]
    seeds += [env.reset()[1]["scenario_seed"] for _ in range(20)]
    assert all(seed in TRAINING_SEEDS for seed in seeds)
    assert len(set(seeds)) == 21
    assert env.reset(seed=5)[1]["scenario_seed"] == seeds[0]
    assert not set(TRAINING_SEEDS) & set(VALIDATION_SEEDS)
    assert max(VALIDATION_SEEDS) < 2_000_000  # the final test seeds are never used here


def test_step_needs_a_reset() -> None:
    with pytest.raises(RuntimeError, match="reset"):
        FlightEnv("1").step(np.zeros(3, np.float32))


# Endings: terminated or truncated


def flags(
    monkeypatch: pytest.MonkeyPatch, scenario: Scenario, hold: Target | None = None
) -> tuple[bool, bool, float, dict[str, Any]]:
    """Fly this scenario straight on in the environment, and return its last step."""
    monkeypatch.setattr(env_module, "make_task", lambda *_: Task(scenario, hold))
    env = FlightEnv("1" if hold else "2")
    env.reset(seed=1)
    while True:
        _, reward, terminated, truncated, info = env.step(np.zeros(3, np.float32))
        if terminated or truncated:
            with pytest.raises(RuntimeError):
                env.step(np.zeros(3, np.float32))
            return terminated, truncated, float(reward), info
        assert "summary" not in info


FAR = [waypoint(at(0, 150))]


def test_finished_course_is_terminated(monkeypatch: pytest.MonkeyPatch) -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, 2))]])
    terminated, truncated, reward, info = flags(monkeypatch, scenario)
    assert (terminated, truncated) == (True, False)
    assert info["summary"].reason == "all_finished"
    assert reward == pytest.approx(10, abs=0.05)
    assert not info["summary"].failed


def test_time_limit_is_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    scenario = race([start(CENTRE, 90)], [FAR], time_limit_s=2)
    terminated, truncated, reward, info = flags(monkeypatch, scenario)
    assert (terminated, truncated) == (False, True)
    assert info["summary"].decisions == 20
    assert reward > -1  # no penalty for running out of time


def test_leaving_the_map_is_terminated_with_a_penalty(monkeypatch: pytest.MonkeyPatch) -> None:
    terminated, truncated, reward, info = flags(
        monkeypatch, race([start(CENTRE, 90)], [FAR], map_km=2)
    )
    assert (terminated, truncated) == (True, False)
    assert info["summary"].reason == "left_map"
    assert reward == pytest.approx(-100, abs=0.1)


def test_no_fuel_is_terminated_with_a_penalty(monkeypatch: pytest.MonkeyPatch) -> None:
    terminated, _, reward, info = flags(monkeypatch, race([start(CENTRE, 90)], [FAR], fuel_kg=0.5))
    assert terminated
    assert info["summary"].reason == "fuel_empty"
    assert reward == pytest.approx(-100, abs=0.1)


def test_hold_ignores_waypoints(monkeypatch: pytest.MonkeyPatch) -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, 0.5))]], time_limit_s=3)
    terminated, truncated, _, info = flags(monkeypatch, scenario, Target(7000, 90, 250))
    assert (terminated, truncated) == (False, True)
    assert info["summary"].waypoints_reached == 0


# Rewards in real flights


def test_no_false_penalty_when_the_waypoint_changes() -> None:
    """The next waypoint is 20 km away, but reaching the first must not cost 20 points."""
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, 2)), waypoint(at(90, 22))]])
    flight = episode(scenario)
    straight = Target(7000, 90, 250)
    parts = [flight.fly(straight, STILL) for _ in range(60)]
    (reached,) = [number for number, part in enumerate(parts) if part["waypoint"]]
    assert parts[reached]["waypoint"] == 10
    for part in parts:
        assert part["progress"] == pytest.approx(0.025, abs=0.002)  # 25 m in every decision


def test_total_progress_is_the_distance_flown_towards_the_waypoints() -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, 5))]])
    flight = episode(scenario)
    while flight.end_reason is None:
        flight.fly(Target(7000, 90, 250), STILL)
    summary = flight.summary()
    assert summary.parts["progress"] == pytest.approx(4, abs=0.03)  # until 1 km before it
    assert summary.parts["fuel"] == pytest.approx(-0.1 * summary.fuel_used_kg)
    assert summary.reward == pytest.approx(sum(summary.parts.values()))


@pytest.mark.parametrize(
    ("target", "mirrored"),
    [
        (Target(8000, 90, 250), Target(6000, 90, 250)),
        (Target(6000, 90, 250), Target(8000, 90, 250)),
        (Target(7000, 180, 250), Target(7000, 0, 250)),
        (Target(7000, 0, 250), Target(7000, 180, 250)),
        (Target(7000, 90, 280), Target(7000, 90, 220)),
        (Target(8000, 180, 280), Target(6000, 0, 220)),
    ],
)
def test_hold_flying_towards_the_target_scores_more_than_away(
    target: Target, mirrored: Target
) -> None:
    """From 1,000 m and 90 degrees away, for 10 s, with real flights through the action format."""

    def score(aim: Target) -> float:
        flight = episode(race([start(CENTRE, 90)], [FAR]), target)
        total = 0.0
        for _ in range(100):
            action = to_action(aim, flight.state)
            total += sum(flight.fly(to_target(action, flight.state, LIMITS), action).values())
        return total

    stay = Target(7000, 90, 250)
    assert score(target) > score(stay) > score(mirrored)


# Stages and gates


def test_stages() -> None:
    seed = 123
    hold = make_task(CONFIG.stages["1"], seed, GENERATOR, CONFIG.hold)
    calm = make_task(CONFIG.stages["2"], seed, GENERATOR, CONFIG.hold)
    full = make_task(CONFIG.stages["3"], seed, GENERATOR, CONFIG.hold)
    assert hold == make_task(CONFIG.stages["1"], seed, GENERATOR, CONFIG.hold)
    assert hold.hold is not None
    assert hold.scenario.time_limit_s == 120
    assert calm.hold is None
    assert [task.scenario.environment.wind_mps for task in (hold, calm)] == [0, 0]
    assert [task.scenario.aircraft[0].fuel_kg for task in (hold, calm)] == [3000, 3000]
    assert full.scenario.environment.wind_mps > 0
    assert full.scenario.aircraft[0].fuel_kg != 3000


def test_hold_targets_use_the_whole_range() -> None:
    changes = []
    for seed in range(200):
        task = make_task(CONFIG.stages["1"], seed, GENERATOR, CONFIG.hold)
        begin, target = task.scenario.aircraft[0].start, task.hold
        assert target is not None
        assert 5000 <= target.alt_m <= 9000
        assert 220 <= target.speed_mps <= 280
        changes.append(
            (target.alt_m - begin.alt_m, shortest_turn(begin.heading_deg, target.heading_deg))
        )
    heights, turns = zip(*changes, strict=True)
    assert min(heights) < -900
    assert max(heights) > 900
    assert min(turns) < -80
    assert max(turns) > 80


def summary(**changes: Any) -> Summary:  # noqa: ANN401
    base = Summary(
        seed=1,
        reason="time_limit",
        reward=0,
        honest_reward=0,
        parts={"height": 0},
        decisions=1200,
        time_s=120,
        fuel_used_kg=40,
        fuel_needed_kg=40,
        waypoints_reached=0,
        waypoints_total=5,
        on_target=1.0,
        limit_decisions=0,
        roughness=0,
        throttle_travel=0,
        speed_mps=250,
        speed_climbing_mps=None,
        speed_descending_mps=None,
        closest_distance_m=None,
    )
    return dataclasses.replace(base, **changes)


def test_gate_of_stage_1() -> None:
    assert check_gate("1", [summary()] * 19 + [summary(on_target=0)]).passed  # exactly 95%
    assert not check_gate("1", [summary()] * 9 + [summary(on_target=0.4)]).passed
    assert not check_gate("1", [summary()] * 99 + [summary(reason="crashed")]).passed


def test_gate_of_stage_2() -> None:
    done = summary(reason="all_finished", waypoints_reached=5)
    late = summary(waypoints_reached=0)
    assert check_gate("2", [done] * 19 + [late]).passed
    assert not check_gate("2", [done] * 18 + [late] * 2).passed
    assert not check_gate(
        "2", [done] * 99 + [summary(reason="left_map", waypoints_reached=5)]
    ).passed


def test_gate_of_stage_3_compares_with_the_tuned_rules_pilot() -> None:
    ours = [summary(reason="all_finished", waypoints_reached=5, reward=100.0)] * 10
    worse = [summary(reason="all_finished", waypoints_reached=5, reward=99.9)] * 10
    assert check_gate("3", ours, ours).passed  # "not lower", so equal is enough
    assert check_gate("3", ours, worse).passed
    gate = check_gate("3", worse, ours)
    assert not gate.passed
    assert "must not be lower" in gate.text


def test_metrics_of_a_flight() -> None:
    """The jet accelerates for 1 s with a jump of the speed action at the start and the end."""
    flight = episode(race([start(CENTRE, 90)], [FAR], time_limit_s=2))
    for number in range(20):
        action = (0.0, 0.0, 1.0 if number < 10 else 0.0)
        flight.fly(to_target(action, flight.state, LIMITS), action)
    result = flight.summary()
    assert result.roughness == pytest.approx(2 / 20)  # two changes of 1 in 20 decisions
    assert result.throttle_travel > 0.1
    assert result.speed_mps > 250
    assert result.speed_climbing_mps is None
    assert result.closest_distance_m is None
    assert result.limit_decisions == 0


# The rules pilot through the action format


@pytest.mark.slow
def test_the_action_format_can_fly_as_well_as_the_rules_pilot() -> None:
    """If this fails, no network could do it either."""
    for stage, seed in (("1", VALIDATION_SEEDS[0]), ("3", VALIDATION_SEEDS[1])):
        direct = fly(Flight(stage, seed, "rules", False, load_waypoint_reward(1)))
        squeezed = fly(Flight(stage, seed, "rules_as_actions", False, load_waypoint_reward(1)))
        assert squeezed.reward == pytest.approx(direct.reward, abs=0.5)
        assert squeezed.reason == direct.reason


def test_scores_are_the_same_in_other_processes() -> None:
    seeds = VALIDATION_SEEDS[:3]
    parallel = fly_all("1", "random", seeds, False, 2, load_waypoint_reward(1))
    assert parallel == [
        fly(Flight("1", seed, "random", False, load_waypoint_reward(1))) for seed in seeds
    ]

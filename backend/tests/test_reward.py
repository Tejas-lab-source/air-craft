"""Every part of the reward against numbers worked out by hand."""

import dataclasses
import math
from itertools import pairwise

import pytest

from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.rl.reward import (
    HoldFlown,
    WaypointFlown,
    hold_reward,
    load_hold_reward,
    load_waypoint_reward,
    waypoint_reward,
)
from aircraft.simulation.jsbsim_engine import AircraftEngine, StartState

WAYPOINTS = load_waypoint_reward(1)
HOLD = load_hold_reward()
QUIET = WaypointFlown(
    action=(0, 0, 0),
    previous_action=(0, 0, 0),
    limit_exceeded=False,
    failed=False,
    progress_m=0,
    fuel_kg=0,
    fuel_needed_kg=0,
    waypoints_reached=0,
    too_close=False,
)
PERFECT = HoldFlown((0, 0, 0), (0, 0, 0), False, False, 0, 0, 0)


@pytest.mark.parametrize(
    ("change", "part", "points"),
    [
        ({"progress_m": 25.0}, "progress", 0.025),  # 25 m closer at 1 point per km
        ({"progress_m": -25.0}, "progress", -0.025),
        ({"fuel_kg": 0.03}, "fuel", -0.003),
        ({}, "time", -0.005),
        # Changes of 0.5, 1 and 0.2: 0.25 + 1 + 0.04 = 1.29
        ({"action": (0.5, -1, 0.2)}, "smoothness", -0.00645),
        ({"action": (1, 1, 1), "previous_action": (1, 1, 1)}, "smoothness", 0),
        ({"limit_exceeded": True}, "limits", -0.05),
        ({"too_close": True}, "separation", -0.05),
        ({"waypoints_reached": 1}, "waypoint", 10),
        ({"failed": True}, "failure", -100),
    ],
)
def test_waypoint_parts(change: dict[str, object], part: str, points: float) -> None:
    parts = waypoint_reward(dataclasses.replace(QUIET, **change), WAYPOINTS)  # type: ignore[arg-type]
    assert parts[part] == pytest.approx(points)
    # Everything else is as in a quiet decision: only the time costs something.
    others = {name: value for name, value in parts.items() if name != part and name != "time"}
    assert not any(others.values())


def test_a_quiet_decision_costs_only_time() -> None:
    assert sum(waypoint_reward(QUIET, WAYPOINTS).values()) == pytest.approx(-0.005)


@pytest.mark.parametrize(
    ("change", "part", "points"),
    [
        ({}, "height", 0.4),
        ({}, "heading", 0.4),
        ({}, "speed", 0.2),
        # At the narrow width: 0.5 * exp(-1) + 0.5 * exp(-narrow / wide)
        ({"alt_error_m": 100.0}, "height", 0.4 * 0.5 * (math.exp(-1) + math.exp(-0.1))),
        ({"heading_error_deg": -5.0}, "heading", 0.4 * 0.5 * (math.exp(-1) + math.exp(-1 / 12))),
        ({"speed_error_mps": 10.0}, "speed", 0.2 * 0.5 * (math.exp(-1) + math.exp(-0.2))),
        # Far away only the wide part is left.
        ({"alt_error_m": -1000.0}, "height", 0.073576),
        ({"heading_error_deg": 90.0}, "heading", 0.044626),
        ({"speed_error_mps": -50.0}, "speed", 0.036788),
        ({"action": (0, 2, 0)}, "smoothness", -0.02),
        ({"limit_exceeded": True}, "limits", -0.05),
        ({"failed": True}, "failure", -100),
    ],
)
def test_hold_parts(change: dict[str, object], part: str, points: float) -> None:
    parts = hold_reward(dataclasses.replace(PERFECT, **change), HOLD)  # type: ignore[arg-type]
    assert parts[part] == pytest.approx(points, abs=1e-6)


def test_perfect_hold_gives_one_point() -> None:
    assert sum(hold_reward(PERFECT, HOLD).values()) == pytest.approx(1)


@pytest.mark.parametrize(
    ("name", "error", "step"),
    [("alt_error_m", 1000, 5), ("heading_error_deg", 90, 1), ("speed_error_mps", 50, 0.5)],
)
def test_every_step_towards_the_target_is_worth_more_even_from_far_away(
    name: str, error: float, step: float
) -> None:
    """This is why version 2 exists. In version 1 the difference was practically zero."""

    def points(value: float) -> float:
        flown = dataclasses.replace(PERFECT, **{name: value})  # type: ignore[arg-type]
        return sum(hold_reward(flown, HOLD).values())

    for side in (1, -1):
        errors = [side * (error - number * step) for number in range(int(error / step) + 1)]
        scores = [points(value) for value in errors]
        assert all(later > earlier for earlier, later in pairwise(scores))
        assert points(side * (error - step)) - points(side * error) > 1e-4


def test_version_2_changes_only_the_smoothness() -> None:
    old, new = load_waypoint_reward(1), load_waypoint_reward(2)
    assert (old.smoothness, new.smoothness) == (-0.005, -0.05)
    assert new.model_copy(update={"version": 1, "smoothness": old.smoothness}) == old


def test_version_3_changes_only_which_fuel_is_counted() -> None:
    old, new = load_waypoint_reward(2), load_waypoint_reward(3)
    assert (old.fuel_counted, new.fuel_counted) == ("burned", "needed")
    assert new.model_copy(update={"version": 2, "fuel_counted": "burned"}) == old
    flown = dataclasses.replace(QUIET, fuel_kg=0.03, fuel_needed_kg=0.05)
    assert waypoint_reward(flown, old)["fuel"] == pytest.approx(-0.003)
    assert waypoint_reward(flown, new)["fuel"] == pytest.approx(-0.005)


def fuel_points(version: int, pump: float, period_s: float = 4) -> tuple[float, float]:
    """Fuel points and mean thrust of 100 s of level flight at 250 m/s.

    The throttle goes up and down by `pump` in every period. A slow correction keeps the speed, so
    the average thrust is the same with and without pumping.
    """
    engine = AircraftEngine("f16", StartState(15, 88, 7000, 90, 250), 3000)
    controller = FlightController(load_config(), engine.trim_throttle, afterburner=False)
    config = load_waypoint_reward(version)
    points = thrust = correction = 0.0
    settle, count = 100 * 120, 100 * 120
    for step in range(settle + count):
        before = engine.state
        error = 250 - before.speed_mps
        correction += 0.002 * error / 120
        side = 1 if int(step / 60 / period_s) % 2 else -1
        throttle = engine.trim_throttle + 0.02 * error + 5 * correction + side * pump
        controls = controller.step(Target(7000, 90, 250), before).controls
        after = engine.step(dataclasses.replace(controls, throttle=max(0.0, min(0.5, throttle))))
        if step >= settle:  # judged only when both flights are steady
            flown = dataclasses.replace(
                QUIET,
                fuel_kg=before.fuel_kg - after.fuel_kg,
                fuel_needed_kg=after.fuel_needed_kgps / 120,
            )
            points += waypoint_reward(flown, config)["fuel"]
            thrust += after.thrust_n / count
    return points, thrust


@pytest.mark.parametrize(
    ("pump", "period_s"), [(0.05, 4), (0.1, 1), (0.1, 4), (0.17, 4), (0.17, 10)]
)
def test_pumping_the_throttle_no_longer_pays(pump: float, period_s: float) -> None:
    steady, steady_thrust = fuel_points(2, 0)
    cheated, thrust = fuel_points(2, pump, period_s)
    assert thrust == pytest.approx(steady_thrust, rel=0.01)
    assert cheated > 0.92 * steady  # version 2: pumping loses at least 8% fewer points

    honest_steady, honest_pumped = fuel_points(3, 0)[0], fuel_points(3, pump, period_s)[0]
    assert honest_steady == pytest.approx(steady, rel=0.001)  # steady flying scores as before
    assert honest_pumped <= honest_steady  # version 3: pumping is never better


def test_unknown_version() -> None:
    with pytest.raises(ValueError, match="no waypoint reward"):
        load_waypoint_reward(99)

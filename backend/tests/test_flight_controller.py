"""The Flight Controller: step responses, awkward conditions, limits and bad input.

Limits marked "section 10" are the results in PROJECT.md plus the 20% that section 21 allows.
"""

import dataclasses
import json
import math
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest

from aircraft.control.flight_controller import (
    DEFAULT_CONFIG,
    AssistTarget,
    ControllerConfig,
    ControlOutput,
    FlightController,
    Target,
    load_config,
)
from aircraft.control.step_tests import STEP_TESTS, StepResult, StepTest, run_step_test
from aircraft.simulation.jsbsim_engine import AircraftEngine, AircraftState, StartState

CONFIG = load_config()
STEPS_PER_S = 120
BY_NAME = {test.name: test for test in STEP_TESTS}


@cache  # several tests look at the same flight
def fly(test: StepTest, afterburner: bool = True) -> StepResult:
    return run_step_test(test, CONFIG, afterburner)


def settled_within(seconds: float | None, limit: float) -> bool:
    return seconds is not None and seconds <= limit


def make_pair(afterburner: bool = True) -> tuple[AircraftEngine, FlightController]:
    engine = AircraftEngine("f16", StartState(14.6, 87.2, 7000, 90, 250), 3000)
    return engine, FlightController(CONFIG, engine.trim_throttle, afterburner)


def fly_for(
    engine: AircraftEngine,
    controller: FlightController,
    target: Target | AssistTarget,
    seconds: float,
) -> list[ControlOutput]:
    outputs = []
    for _ in range(round(seconds * STEPS_PER_S)):
        outputs.append(controller.step(target, engine.state))
        engine.step(outputs[-1].controls)
    return outputs


def first_step(target: Target | AssistTarget, **state_changes: float) -> ControlOutput:
    """The controller's answer to one invented state."""
    engine, controller = make_pair()
    state: AircraftState = dataclasses.replace(engine.state, **state_changes)  # type: ignore[arg-type]
    return controller.step(target, state)


LEVEL = Target(alt_m=7000, heading_deg=90, speed_mps=250)


# Step tests from section 10


def test_hold_level_does_not_drift() -> None:
    result = fly(BY_NAME["hold"])
    assert result.alt_settle_s == result.heading_settle_s == result.speed_settle_s == 0
    assert result.alt_overshoot_m < 1


def test_climb() -> None:
    result = fly(BY_NAME["climb"])
    assert settled_within(result.alt_settle_s, 35 * 1.2)
    assert result.alt_overshoot_m < 1.2


def test_descend() -> None:
    result = fly(BY_NAME["descend"])
    assert settled_within(result.alt_settle_s, 35 * 1.2)
    assert max(abs(state.speed_mps - 250) for state in result.states) < 3 * 1.2


@pytest.mark.parametrize(("name", "side"), [("turn_right", 1), ("turn_left", -1)])
def test_turn_90_degrees(name: str, side: int) -> None:
    result = fly(BY_NAME[name])
    assert settled_within(result.heading_settle_s, 49 * 1.2)
    assert result.alt_overshoot_m < 8 * 1.2
    assert max(side * state.roll_deg for state in result.states) > 50


def test_30_mps_faster() -> None:
    assert settled_within(fly(BY_NAME["faster"]).speed_settle_s, 10 * 1.2)


def test_combined_change() -> None:
    result = fly(BY_NAME["combined"])
    for seconds in (result.alt_settle_s, result.heading_settle_s, result.speed_settle_s):
        assert settled_within(seconds, 53 * 1.2)
    assert result.max_g < 4 * 1.2
    assert result.max_sideslip_deg < 3.3 * 1.2


@pytest.mark.parametrize(("name", "side"), [("north_right", 1), ("north_left", -1)])
def test_turn_across_north_takes_the_short_way(name: str, side: int) -> None:
    result = fly(BY_NAME[name])
    assert result.heading_settle_s is not None
    # The long way round would need a steep bank to the other side.
    assert min(side * state.roll_deg for state in result.states) > -5
    assert all(s.heading_deg >= 349 or s.heading_deg <= 11 for s in result.states)


# Light and heavy, low and high

CONDITIONS = [
    (alt_m, speed_mps, fuel_kg)
    for alt_m, speed_mps in [
        (1000, 250),
        (3000, 200),
        (5000, 220),
        (9000, 220),
        (9000, 280),
        (11000, 250),
    ]
    for fuel_kg in (500, 3000)
]


@pytest.mark.parametrize(("alt_m", "speed_mps", "fuel_kg"), CONDITIONS)
def test_climb_elsewhere(alt_m: float, speed_mps: float, fuel_kg: float) -> None:
    test = StepTest("", "", 1000, alt_m=alt_m, speed_mps=speed_mps, fuel_kg=fuel_kg)
    result = fly(test)
    assert settled_within(result.alt_settle_s, 35 * 1.2)
    assert result.climb_swing_mps < 1


@pytest.mark.parametrize(("alt_m", "speed_mps", "fuel_kg"), CONDITIONS)
def test_left_turn_elsewhere(alt_m: float, speed_mps: float, fuel_kg: float) -> None:
    result = fly(StepTest("", "", 0, -90, alt_m=alt_m, speed_mps=speed_mps, fuel_kg=fuel_kg))
    assert result.heading_settle_s is not None
    assert result.alt_overshoot_m < 20
    assert result.climb_swing_mps < 1


@pytest.mark.parametrize(("alt_m", "speed_mps", "fuel_kg"), CONDITIONS)
def test_everything_at_once_elsewhere(alt_m: float, speed_mps: float, fuel_kg: float) -> None:
    result = fly(
        StepTest(
            "", "", 1000, -90, -20, alt_m=alt_m, speed_mps=speed_mps, fuel_kg=fuel_kg, seconds=120
        )
    )
    assert result.alt_settle_s is not None
    assert result.heading_settle_s is not None
    assert result.speed_settle_s is not None
    assert result.climb_swing_mps < 1


# Bank protection

NO_PROTECTION = dataclasses.replace(CONFIG, protect_bank_deg=CONFIG.bank_max_deg)


@pytest.mark.parametrize("fuel_kg", [500, 3000])
@pytest.mark.parametrize("turn_deg", [90, -90])
def test_bank_protection_saves_a_slow_high_turn(turn_deg: float, fuel_kg: float) -> None:
    test = StepTest("", "", 0, turn_deg, alt_m=11000, speed_mps=150, fuel_kg=fuel_kg)
    before, after = run_step_test(test, NO_PROTECTION), fly(test)
    assert before.alt_overshoot_m > 100
    assert after.alt_overshoot_m < before.alt_overshoot_m / 4
    assert "bank_to_keep_height" in after.limits
    assert after.heading_settle_s is not None
    # The protection must not make the jet rock from side to side.
    final_banks = [state.roll_deg for state in after.states[-10 * STEPS_PER_S :]]
    assert max(final_banks) - min(final_banks) < 1


@pytest.mark.parametrize("name", ["turn_right", "turn_left", "combined"])
def test_bank_protection_does_not_change_normal_flying(name: str) -> None:
    protected = fly(BY_NAME[name])
    assert "bank_to_keep_height" not in protected.limits
    assert protected.states == run_step_test(BY_NAME[name], NO_PROTECTION).states


def test_bank_protection_also_guards_assisted_flying() -> None:
    steep = AssistTarget(60, 0, 250)
    assert "bank_to_keep_height" not in first_step(steep, aoa_deg=9.0).limits
    assert "bank_to_keep_height" in first_step(steep, aoa_deg=12.0).limits
    # Even at the highest angle of attack a gentle turn stays possible.
    assert "bank_to_keep_height" not in first_step(AssistTarget(20, 0, 250), aoa_deg=30.0).limits


# Afterburner


@pytest.mark.parametrize("name", ["climb", "faster", "combined", "high_climb"])
def test_afterburner_off(name: str) -> None:
    allowed, off = fly(BY_NAME[name]), fly(BY_NAME[name], False)
    assert any(state.afterburner for state in allowed.states)
    assert not any(state.afterburner for state in off.states)
    assert max(state.throttle for state in off.states) <= 0.5
    assert off.fuel_used_kg < allowed.fuel_used_kg
    assert off.alt_settle_s is not None
    assert off.speed_settle_s is not None


def test_without_afterburner_the_climb_waits_for_speed() -> None:
    slow = Target(8000, 90, 280)
    engine, controller = make_pair(afterburner=False)
    outputs = fly_for(engine, controller, slow, 5)
    assert "climb_to_keep_speed" in outputs[-1].limits
    assert engine.state.alt_m < 7010
    engine, controller = make_pair(afterburner=True)
    fly_for(engine, controller, slow, 5)
    assert engine.state.alt_m > 7050


def test_afterburner_can_be_switched_off_in_flight() -> None:
    engine, controller = make_pair()
    faster = Target(7000, 90, 300)
    fly_for(engine, controller, faster, 4)
    assert engine.state.afterburner
    controller.afterburner = False
    outputs = fly_for(engine, controller, faster, 60)
    assert max(output.controls.throttle for output in outputs) <= 0.5
    assert engine.state.speed_mps == pytest.approx(300, abs=2)


# Assisted flying


@pytest.mark.parametrize("bank", [45, -45])
def test_assist_holds_bank_climb_rate_and_speed(bank: float) -> None:
    engine, controller = make_pair()
    fly_for(engine, controller, AssistTarget(bank, 10, 260), 30)
    assert engine.state.roll_deg == pytest.approx(bank, abs=1)
    assert engine.state.climb_mps == pytest.approx(10, abs=0.5)
    assert engine.state.speed_mps == pytest.approx(260, abs=2)


def test_changing_between_target_types_in_flight() -> None:
    engine, controller = make_pair()
    fly_for(engine, controller, AssistTarget(-60, 20, 250), 15)
    outputs = fly_for(engine, controller, LEVEL, 90)
    assert engine.state.alt_m == pytest.approx(7000, abs=20)
    assert engine.state.heading_deg == pytest.approx(90, abs=1)
    # No sudden stick movement when the target type changes.
    elevators = [output.controls.elevator for output in outputs[:STEPS_PER_S]]
    assert max(abs(b - a) for a, b in pairwise(elevators)) < 0.05


# Limits


def test_nothing_is_limited_when_on_target() -> None:
    assert first_step(LEVEL).limits == ()


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (Target(20_000, 90, 250), "target_altitude"),
        (Target(500, 90, 250), "target_altitude"),
        (Target(7000, 90, 500), "target_speed"),
        (Target(7000, 90, 100), "target_speed"),
        (Target(7000, 180, 250), "bank"),
        (Target(8000, 90, 250), "climb_rate"),
        (AssistTarget(80, 0, 250), "bank"),
        (AssistTarget(0, -90, 250), "climb_rate"),
        (AssistTarget(30, 0, 250), "bank_rate"),
        (AssistTarget(0, 20, 250), "climb_acceleration"),
        (Target(7000, 90, 300), "throttle"),
    ],
)
def test_limits_are_reported(target: Target | AssistTarget, expected: str) -> None:
    assert expected in first_step(target).limits


@pytest.mark.parametrize(
    ("changes", "surface"),
    [
        ({"roll_deg": -170.0}, "aileron"),
        ({"climb_mps": 200.0}, "elevator"),
        ({"climb_mps": -200.0}, "elevator"),
        ({"sideslip_deg": 10.0}, "rudder"),
    ],
)
def test_surfaces_stop_at_their_limits(changes: dict[str, float], surface: str) -> None:
    output = first_step(LEVEL, **changes)
    assert surface in output.limits
    allowed = {1.0, -1.0, 0.44} if surface == "elevator" else {1.0, -1.0}
    assert getattr(output.controls, surface) in allowed


def test_a_target_above_the_envelope_stops_at_the_envelope() -> None:
    engine = AircraftEngine("f16", StartState(14.6, 87.2, 11_500, 90, 280), 1500)
    controller = FlightController(CONFIG, engine.trim_throttle)
    fly_for(engine, controller, Target(20_000, 90, 280), 60)
    assert engine.state.alt_m == pytest.approx(12_000, abs=20)


def test_integrators_do_not_wind_up() -> None:
    """After a long time with an impossible error, the controls must recover at once."""
    engine, controller = make_pair()
    stuck = dataclasses.replace(engine.state, speed_mps=200.0, climb_mps=-100.0, roll_deg=60.0)
    for _ in range(60 * STEPS_PER_S):
        controller.step(LEVEL, stuck)
    recovered = controller.step(LEVEL, dataclasses.replace(engine.state, speed_mps=260.0))
    # Limits: throttle integrator empty (0.33 - 0.5), roll 0.2 and pitch 0.4 from the config.
    assert recovered.controls.throttle == 0
    assert abs(recovered.controls.aileron) <= 0.2 + 1e-6
    assert abs(recovered.controls.elevator) <= 0.4 + 1e-6


# Repeatability and bad input


def test_same_flight_is_identical() -> None:
    test = dataclasses.replace(BY_NAME["combined"], seconds=20)
    assert run_step_test(test, CONFIG).states == run_step_test(test, CONFIG).states


@pytest.mark.parametrize("field", ["alt_m", "heading_deg", "speed_mps"])
def test_nan_target_is_rejected(field: str) -> None:
    with pytest.raises(ValueError, match="finite"):
        first_step(dataclasses.replace(LEVEL, **{field: math.nan}))


def test_gains_come_from_the_file(tmp_path: Path) -> None:
    values = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    values["bank_max_deg"] = 20
    path = tmp_path / "gentle.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    gentle: ControllerConfig = load_config(path)
    result = run_step_test(dataclasses.replace(BY_NAME["turn_right"], seconds=20), gentle)
    assert 19 < max(state.roll_deg for state in result.states) < 25


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"version": 2}, "version"),
        ({"surprise": 1}, "surprise"),
        ({"khdg": None}, "khdg"),
        ({"khdg": "3"}, "khdg"),
        ({"khdg": -3}, "khdg"),
    ],
)
def test_bad_config_is_rejected(changes: dict[str, object], message: str, tmp_path: Path) -> None:
    values = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8")) | changes
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_missing_gain_is_named(tmp_path: Path) -> None:
    values = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    del values["kalt"]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    with pytest.raises(ValueError, match="kalt"):
        load_config(path)

"""The JSBSim engine: start-up, physics sanity, signs, fuel, repeatability and errors."""

import ast
import dataclasses
import math
from collections.abc import Callable
from pathlib import Path

import pytest

from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.simulation.geo import LatLon, bearing_deg, distance_m
from aircraft.simulation.jsbsim_engine import (
    AircraftEngine,
    AircraftState,
    Controls,
    EngineError,
    StartState,
)

START = StartState(lat=14.6, lon=87.2, alt_m=7000, heading_deg=90, speed_mps=250)
STEPS_PER_S = 120


def make_engine(start: StartState = START, fuel_kg: float = 3000) -> AircraftEngine:
    return AircraftEngine("f16", start, fuel_kg)


def level_pilot(engine: AircraftEngine) -> Callable[[], Controls]:
    """The Flight Controller, holding the height, heading and speed the engine has now."""
    controller = FlightController(load_config(), engine.trim_throttle)
    now = engine.state
    target = Target(now.alt_m, now.heading_deg, now.speed_mps)
    return lambda: controller.step(target, engine.state).controls


def fly_level(engine: AircraftEngine, seconds: float) -> list[AircraftState]:
    pilot = level_pilot(engine)
    return [engine.step(pilot()) for _ in range(round(seconds * STEPS_PER_S))]


def apply_for_half_a_second(
    aileron: float = 0, elevator: float = 0, rudder: float = 0
) -> AircraftState:
    engine = make_engine()
    controls = Controls(aileron, elevator, rudder, engine.trim_throttle)
    for _ in range(STEPS_PER_S // 2):
        engine.step(controls)
    return engine.state


# Start-up


def test_starts_trimmed_in_the_requested_state() -> None:
    engine = make_engine()
    state = engine.state
    assert state.sim_time_s == 0
    assert state.lat == pytest.approx(14.6)
    assert state.lon == pytest.approx(87.2)
    assert state.alt_m == pytest.approx(7000)
    assert state.heading_deg == pytest.approx(90)
    assert state.speed_mps == pytest.approx(250)
    assert state.climb_mps == pytest.approx(0, abs=1e-6)
    assert state.roll_deg == pytest.approx(0, abs=1e-6)
    assert state.fuel_kg == pytest.approx(3000)
    # PROJECT.md section 8.3 shows these values for this flight condition.
    assert state.pitch_deg == pytest.approx(1.7, abs=0.05)
    assert state.aoa_deg == pytest.approx(1.7, abs=0.05)
    assert engine.trim_throttle == pytest.approx(0.33, abs=0.005)
    assert state.mass_kg - state.fuel_kg == pytest.approx(10993 - 2996.2, abs=0.5)


@pytest.mark.parametrize("heading", [0.0, 270.0, 359.9])
def test_heading_stays_in_range(heading: float) -> None:
    engine = make_engine(dataclasses.replace(START, heading_deg=heading))
    for state in fly_level(engine, 2):
        assert 0 <= state.heading_deg < 360


def test_different_fuel_changes_the_mass() -> None:
    difference = make_engine(fuel_kg=3000).state.mass_kg - make_engine(fuel_kg=1500).state.mass_kg
    assert difference == pytest.approx(1500)


# Level flight


@pytest.mark.parametrize(("alt_m", "speed_mps"), [(7000, 250), (5000, 220), (9000, 280)])
def test_level_flight_for_60_s(alt_m: float, speed_mps: float) -> None:
    engine = make_engine(dataclasses.replace(START, alt_m=alt_m, speed_mps=speed_mps))
    states = fly_level(engine, 60)
    assert states[-1].sim_time_s == pytest.approx(60)
    assert max(abs(state.alt_m - alt_m) for state in states) < 5
    assert max(abs(state.speed_mps - speed_mps) for state in states) < 1
    assert max(abs(state.roll_deg) for state in states) < 0.1


def test_level_flight_reads_plus_one_g() -> None:
    assert fly_level(make_engine(), 1)[-1].g == pytest.approx(1.0, abs=0.02)


def test_position_agrees_with_speed_and_heading() -> None:
    """Two independent sources: JSBSim's position, and our geography module."""
    engine = make_engine()
    begin = LatLon(engine.state.lat, engine.state.lon)
    last = fly_level(engine, 60)[-1]
    end = LatLon(last.lat, last.lon)
    # At 7 km height the jet covers slightly more distance than its shadow on the sea.
    expected = 250 * 60 * 6_378_137 / (6_378_137 + 7000)
    assert distance_m(begin, end) == pytest.approx(expected, rel=0.001)
    assert bearing_deg(begin, end) == pytest.approx(90, abs=0.2)


# Signs (PROJECT.md section 7)


def test_negative_elevator_pulls_the_nose_up_and_adds_g() -> None:
    pull, push = apply_for_half_a_second(elevator=-0.1), apply_for_half_a_second(elevator=0.1)
    assert pull.pitch_deg > 2.5
    assert pull.pitch_rate_rps > 0
    assert pull.g > 1.2
    assert push.pitch_deg < 1
    assert push.g < 0.8


def test_positive_aileron_rolls_right() -> None:
    assert apply_for_half_a_second(aileron=0.1).roll_deg > 3
    assert apply_for_half_a_second(aileron=-0.1).roll_deg < -3


def test_rudder_opposite_to_sideslip_reduces_it() -> None:
    def sideslip_after(rudder_per_degree: float) -> float:
        engine = make_engine()
        for _ in range(STEPS_PER_S):
            engine.step(Controls(0, 0, 0.5, engine.trim_throttle))
        assert engine.state.sideslip_deg > 0.2
        for _ in range(STEPS_PER_S):
            rudder = rudder_per_degree * engine.state.sideslip_deg
            engine.step(Controls(0, 0, rudder, engine.trim_throttle))
        return abs(engine.state.sideslip_deg)

    assert sideslip_after(-0.5) < sideslip_after(0) < sideslip_after(0.5)


def test_afterburner_starts_above_half_throttle() -> None:
    def after_five_seconds(throttle: float) -> AircraftState:
        engine = make_engine()
        pilot = level_pilot(engine)
        for _ in range(5 * STEPS_PER_S):
            engine.step(dataclasses.replace(pilot(), throttle=throttle))
        return engine.state

    dry, wet = after_five_seconds(0.5), after_five_seconds(0.51)
    assert not dry.afterburner
    assert wet.afterburner
    assert wet.fuel_flow_kgps > 2.5 * dry.fuel_flow_kgps


# Fuel


def test_fuel_flow_at_the_reference_condition() -> None:
    assert fly_level(make_engine(), 10)[-1].fuel_flow_kgps == pytest.approx(0.31, abs=0.01)


def test_fuel_flow_fuel_and_mass_agree() -> None:
    engine = make_engine()
    first = engine.state
    states = fly_level(engine, 60)
    burned = first.fuel_kg - states[-1].fuel_kg
    assert burned == pytest.approx(sum(s.fuel_flow_kgps for s in states) / STEPS_PER_S, abs=1e-6)
    # JSBSim works out the mass before it burns fuel, so mass is one step behind.
    one_step_of_fuel = states[-1].fuel_flow_kgps / STEPS_PER_S
    lost_mass = first.mass_kg - states[-1].mass_kg
    assert lost_mass == pytest.approx(burned - one_step_of_fuel, abs=1e-3)


def test_empty_tanks_stop_the_engine() -> None:
    last = fly_level(make_engine(fuel_kg=1), 5)[-1]
    assert last.fuel_kg == 0
    assert last.fuel_flow_kgps == 0
    assert last.thrust_n == 0


# Repeatability (golden rule 7)


def test_same_inputs_give_identical_states() -> None:
    assert fly_level(make_engine(), 20) == fly_level(make_engine(), 20)


def test_two_engines_do_not_disturb_each_other() -> None:
    """Two jets stepped in one loop must match the same two flights made alone."""
    west = dataclasses.replace(START, alt_m=5000, heading_deg=270)
    alone = [fly_level(make_engine(), 5), fly_level(make_engine(west), 5)]

    engines = [make_engine(), make_engine(west)]
    pilots = [level_pilot(engine) for engine in engines]
    together: list[list[AircraftState]] = [[], []]
    for _ in range(5 * STEPS_PER_S):
        for engine, pilot, states in zip(engines, pilots, together, strict=True):
            states.append(engine.step(pilot()))
    assert together == alone


# Errors


def test_impossible_start_names_the_conditions() -> None:
    with pytest.raises(EngineError, match=r"speed_mps=80.*fuel 3000 kg"):
        make_engine(dataclasses.replace(START, speed_mps=80))


@pytest.mark.parametrize("fuel_kg", [0, -1, 3163, math.nan])
def test_bad_fuel_is_rejected(fuel_kg: float) -> None:
    with pytest.raises(ValueError, match="Fuel"):
        make_engine(fuel_kg=fuel_kg)


def test_other_bad_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown aircraft model"):
        AircraftEngine("f22", START, 3000)
    with pytest.raises(ValueError, match="finite"):
        make_engine(dataclasses.replace(START, alt_m=math.nan))
    with pytest.raises(ValueError, match="dt"):
        AircraftEngine("f16", START, 3000, dt=0)


@pytest.mark.parametrize("name", ["aileron", "elevator", "rudder", "throttle"])
@pytest.mark.parametrize("value", [-1.01, 1.01, math.nan])
def test_bad_controls_are_rejected(name: str, value: float) -> None:
    controls = {"aileron": 0.0, "elevator": 0.0, "rudder": 0.0, "throttle": 0.3, name: value}
    with pytest.raises(ValueError, match=name):
        Controls(**controls)


def test_a_failed_step_keeps_the_last_valid_state(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = make_engine()
    controls = Controls(0, 0, 0, engine.trim_throttle)
    good = engine.step(controls)
    broken = dataclasses.replace(good, alt_m=math.nan)
    monkeypatch.setattr(engine, "_read_state", lambda: broken)
    with pytest.raises(EngineError, match="non-finite"):
        engine.step(controls)
    assert engine.state == good


# Golden rule 8


def test_only_the_engine_imports_jsbsim_and_units() -> None:
    package = Path(__file__).parents[1] / "aircraft"
    users = set()
    for path in package.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}" for alias in node.names]
                names.append(node.module or "")
            if any(n.split(".")[0] == "jsbsim" or "simulation.units" in n for n in names):
                users.add(path.name)
    assert users == {"jsbsim_engine.py"}


# The fuel loophole of JSBSim's engine model


def fuel_of(pump_s: float) -> tuple[float, float, float]:
    """Burned fuel, needed fuel and mean thrust in 60 s, with a steady or a pumped throttle."""
    engine = make_engine()
    pilot = level_pilot(engine)
    needed = thrust = 0.0
    seconds = 60
    for step in range(seconds * STEPS_PER_S):
        controls = pilot()
        if pump_s:
            is_up = int(step / STEPS_PER_S / pump_s) % 2 == 0
            controls = dataclasses.replace(controls, throttle=0.45 if is_up else 0.2)
        state = engine.step(controls)
        needed += state.fuel_needed_kgps / STEPS_PER_S
        thrust += state.thrust_n / (seconds * STEPS_PER_S)
    return 3000 - engine.state.fuel_kg, needed, thrust


def test_needed_fuel_equals_burned_fuel_with_a_steady_throttle() -> None:
    burned, needed, _ = fuel_of(pump_s=0)
    assert needed == pytest.approx(burned, rel=0.001)


def test_needed_fuel_shows_what_a_pumped_throttle_hides() -> None:
    burned, needed, thrust = fuel_of(pump_s=2)
    steady_burned, _, steady_thrust = fuel_of(pump_s=0)
    assert burned / thrust < 0.8 * steady_burned / steady_thrust  # the loophole
    assert needed / thrust > 0.95 * steady_burned / steady_thrust  # the honest number


@pytest.mark.parametrize(
    ("controls", "surface", "motion"),
    [
        ((0.3, 0.0, 0.0), "aileron_deg", "roll_deg"),
        ((0.0, -0.2, 0.0), "elevator_deg", "pitch_rate_rps"),
        ((0.0, 0.0, -0.3), "rudder_deg", "yaw_rate_rps"),
    ],
)
def test_a_positive_surface_moves_the_jet_right_or_up(
    controls: tuple[float, float, float], surface: str, motion: str
) -> None:
    """For drawing: a surface with the wrong sign would move against the jet."""
    changes = []
    for side in (1, -1):
        engine = AircraftEngine("f16", StartState(15, 88, 7000, 90, 250), 3000)
        aileron, elevator, rudder = (side * value for value in controls)
        for _ in range(20):
            state = engine.step(Controls(aileron, elevator, rudder, engine.trim_throttle))
        changes.append((getattr(state, surface), getattr(state, motion)))
    (surface_plus, motion_plus), (surface_minus, motion_minus) = changes
    assert surface_plus > surface_minus + 0.1
    assert motion_plus > motion_minus

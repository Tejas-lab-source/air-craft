"""Two aircraft on one clock, and wind."""

import pytest

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Environment, Scenario
from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.scenarios.loader import load_preset
from aircraft.simulation.geo import LatLon, to_local
from aircraft.simulation.jsbsim_engine import (
    AircraftEngine,
    AircraftState,
    Controls,
    StartState,
    Wind,
)
from aircraft.simulation.world import World

CONFIG = load_config()
STEPS_PER_S = 120
TARGETS: dict[AircraftId, Target] = {"A": Target(7500, 140, 260), "B": Target(6500, 200, 240)}


def with_wind(scenario: Scenario, mps: float, from_deg: float) -> Scenario:
    wind = Environment(wind_mps=mps, wind_from_deg=from_deg)
    return scenario.model_copy(update={"environment": wind})


def fly(scenario: Scenario, seconds: float) -> list[dict[AircraftId, AircraftState]]:
    """Fly every aircraft of the scenario to its target in TARGETS."""
    world = World(scenario)
    controllers = {
        name: FlightController(CONFIG, throttle) for name, throttle in world.trim_throttles.items()
    }
    history = []
    for _ in range(round(seconds * STEPS_PER_S)):
        states = world.states
        history.append(
            world.step(
                {
                    name: controller.step(TARGETS[name], states[name]).controls
                    for name, controller in controllers.items()
                }
            )
        )
    return history


@pytest.mark.parametrize("wind", [(0, 0), (15, 220)])
def test_two_jets_fly_exactly_as_they_do_alone(wind: tuple[float, float]) -> None:
    both = with_wind(load_preset("preset_1").scenario, *wind)
    together = fly(both, 30)
    for jet in both.aircraft:
        alone = fly(both.model_copy(update={"aircraft": (jet,)}), 30)
        assert [states[jet.id] for states in alone] == [states[jet.id] for states in together]


def test_a_world_repeats_exactly() -> None:
    scenario = with_wind(load_preset("preset_4").scenario, 10, 30)
    assert fly(scenario, 10) == fly(scenario, 10)


def test_everything_shares_one_clock() -> None:
    world = World(load_preset("preset_4").scenario)
    assert world.sim_time_s == 0
    controls: dict[AircraftId, Controls] = {
        name: Controls(0, 0, 0, throttle) for name, throttle in world.trim_throttles.items()
    }
    for _ in range(STEPS_PER_S):
        world.step(controls)
    assert world.sim_time_s == 1
    assert [state.sim_time_s for state in world.states.values()] == [1, 1]
    assert [(carrier.lat, carrier.lon) for carrier in world.carriers] == [(14.2, 86.8)]


def test_every_aircraft_needs_controls() -> None:
    world = World(load_preset("preset_1").scenario)
    with pytest.raises(ValueError, match="exactly"):
        world.step({"A": Controls(0, 0, 0, 0.3)})
    assert world.sim_time_s == 0


# Wind. Movement is measured from positions, not from the speed JSBSim reports.


def fly_straight(heading_deg: float, wind: Wind) -> tuple[float, float, AircraftState]:
    """Metres moved east and north in 60 s while holding heading and airspeed."""
    engine = AircraftEngine("f16", StartState(15, 88, 7000, heading_deg, 250), 3000, wind=wind)
    controller = FlightController(CONFIG, engine.trim_throttle)
    for _ in range(60 * STEPS_PER_S):
        engine.step(controller.step(Target(7000, heading_deg, 250), engine.state).controls)
    moved = to_local(LatLon(15, 88), LatLon(engine.state.lat, engine.state.lon))
    return moved.east_m, moved.north_m, engine.state


@pytest.mark.parametrize(
    ("heading", "wind_from", "ground_speed"),
    [
        (90, 270, 270),  # flying east, wind from the west: tailwind
        (90, 90, 230),  # flying east, wind from the east: headwind
        (0, 180, 270),  # flying north, wind from the south: tailwind
        (0, 0, 230),
        (225, 45, 270),
        (225, 225, 230),
    ],
)
def test_tailwind_is_faster_and_headwind_slower(
    heading: float, wind_from: float, ground_speed: float
) -> None:
    east, north, state = fly_straight(heading, Wind(20, wind_from))
    # At 7 km height the jet covers slightly more distance than its shadow on the sea.
    assert (east**2 + north**2) ** 0.5 / 60 == pytest.approx(ground_speed, rel=0.003)
    assert state.ground_speed_mps == pytest.approx(ground_speed, abs=0.5)
    assert state.speed_mps == pytest.approx(250, abs=0.5)  # the airspeed does not change


@pytest.mark.parametrize(
    ("wind_from", "drift_north"),
    [(0, -1200), (180, 1200)],  # 20 m/s for 60 s
)
def test_side_wind_pushes_the_jet_away_from_where_it_comes(
    wind_from: float, drift_north: float
) -> None:
    _, calm_north, _ = fly_straight(90, Wind())
    _, north, state = fly_straight(90, Wind(20, wind_from))
    assert north - calm_north == pytest.approx(drift_north, rel=0.02)
    assert state.heading_deg == pytest.approx(90, abs=0.2)
    assert state.sideslip_deg == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize("wind_from", [0, 60, 135, 270])
def test_a_windy_start_is_as_calm_as_a_still_one(wind_from: float) -> None:
    """The jet must start balanced: no jump in airspeed, no sideslip and no roll."""
    start = StartState(15, 88, 7000, 90, 250)
    calm = AircraftEngine("f16", start, 3000)
    windy = AircraftEngine("f16", start, 3000, wind=Wind(20, wind_from))
    # Not identical: over the curved Earth, ground speed changes the weight very slightly.
    assert windy.trim_throttle == pytest.approx(calm.trim_throttle, abs=0.001)
    for _ in range(STEPS_PER_S):
        for engine in (calm, windy):
            engine.step(Controls(0, 0, 0, engine.trim_throttle))
    for name in ("speed_mps", "heading_deg", "roll_deg", "sideslip_deg", "climb_mps"):
        after_calm, after_wind = getattr(calm.state, name), getattr(windy.state, name)
        assert after_wind == pytest.approx(after_calm, abs=0.02), name


def test_the_world_uses_the_wind_of_the_scenario() -> None:
    states = World(with_wind(load_preset("preset_1").scenario, 20, 270)).states
    assert states["A"].ground_speed_mps == pytest.approx(270)  # flies east
    assert states["B"].ground_speed_mps == pytest.approx(230)  # flies west


@pytest.mark.parametrize("wind", [Wind(-1, 0), Wind(float("nan"), 0), Wind(5, float("inf"))])
def test_bad_wind_is_rejected(wind: Wind) -> None:
    with pytest.raises(ValueError, match="Wind"):
        AircraftEngine("f16", StartState(15, 88, 7000, 90, 250), 3000, wind=wind)

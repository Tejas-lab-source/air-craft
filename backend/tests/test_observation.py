"""The 42 numbers a pilot sees, and the proof that nothing hidden leaks into them."""

import dataclasses
import math
import random

import numpy as np
import pytest

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Contact
from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.rl.observation import (
    OBSERVATION_SIZE,
    Action,
    Goal,
    ObservationVector,
    build_observation,
    hold_goal,
)
from aircraft.scenarios.loader import PRESET_IDS, load_preset
from aircraft.sensors.errors import Track, load_sensor_config
from aircraft.sensors.suite import Sensors, Tracks
from aircraft.simulation.geo import LatLon
from aircraft.simulation.jsbsim_engine import AircraftState
from aircraft.simulation.world import World
from tests.test_sensors import BASE, HERE, NEAR, PRESET_4, at, place, watch, with_b

AREA = PRESET_4.map
NOTHING = Tracks(None, None)
NO_ACTION: Action = (0, 0, 0)
GOAL = Goal(
    direction_deg=120,
    distance_m=20_000,
    alt_m=7500,
    speed_mps=260,
    waypoints_left=0.6,
    next_turn_deg=-45,
)


def test_every_value_by_hand() -> None:
    own = dataclasses.replace(
        BASE,
        lat=HERE.lat,
        lon=HERE.lon,
        alt_m=7000,
        speed_mps=240,
        climb_mps=20,
        pitch_deg=30,
        roll_deg=-60,
        heading_deg=90,
        roll_rate_rps=0.5,
        pitch_rate_rps=-0.2,
        yaw_rate_rps=0.1,
        aoa_deg=5,
        sideslip_deg=-2,
        g=3,
        fuel_kg=1581,
        throttle=0.4,
    )
    there = at(60, 50)
    contact = Contact(
        id="T1", source="own", lat=there.lat, lon=there.lon, alt_m=8000, age_s=2, error_m=100
    )
    carrier = contact.model_copy(update={"source": "carrier", "age_s": 5.0, "error_m": 400.0})
    tracks = Tracks(Track(contact, 300), Track(carrier, -150))
    half, high = 0.5, math.sqrt(3) / 2
    distance = math.hypot(50, 1) / 200

    observation = build_observation(own, GOAL, (0.1, -0.2, 0.3), tracks, AREA)
    assert observation.tolist() == pytest.approx(
        [
            *(0.7, 0.8, 0.2, half, -high, half, 0.25, -0.2, 0.1),  # 0 to 8: movement
            *(0.2, -0.2, 0.25, 0.5, 0.4),  # 9 to 13: angles, g, fuel, throttle
            *(half, high, 0.4, 0.5, 0.4, 0.6),  # 14 to 19: goal, 30 degrees to the right
            *(-math.sqrt(0.5), math.sqrt(0.5)),  # 20, 21: next turn, 45 degrees left
            *(0.1, -0.2, 0.3),  # 22 to 24: previous action
            1,  # 25: the edge is more than 50 km away, so clipped
            *(1, -half, high, distance, 0.2, 0.5, 0.2, 0.05),  # 26 to 33: own radar
            *(1, -half, high, distance, 0.2, -0.25, 0.5, 0.2),  # 34 to 41: carrier
        ],
        abs=1e-5,
    )


def test_unavailable_contacts_are_all_zero_and_slots_stay_separate() -> None:
    nothing = build_observation(BASE, GOAL, NO_ACTION, NOTHING, AREA)
    assert not nothing[26:].any()

    both = watch(PRESET_4, NEAR, 60)[-1]["A"]
    own_only = build_observation(NEAR["A"], GOAL, NO_ACTION, Tracks(both.own, None), AREA)
    assert own_only[26] == 1
    assert not own_only[34:].any()
    carrier_only = build_observation(NEAR["A"], GOAL, NO_ACTION, Tracks(None, both.carrier), AREA)
    assert not carrier_only[26:34].any()
    assert carrier_only[34] == 1


def test_hold_goal() -> None:
    own = place(HERE, heading_deg=350)
    observation = build_observation(own, hold_goal(Target(7200, 20, 250)), NO_ACTION, NOTHING, AREA)
    assert observation[14:18].tolist() == pytest.approx([0.5, math.sqrt(3) / 2, 1, 0.2])


@pytest.mark.parametrize(
    ("bearing", "km", "expected"), [(0, 130, 0.4), (90, 190, 0.2), (0, 160, -0.2)]
)
def test_distance_to_the_map_edge(bearing: float, km: float, expected: float) -> None:
    own = place(at(bearing, km, LatLon(15, 88)))
    observation = build_observation(own, GOAL, NO_ACTION, NOTHING, AREA)
    assert observation[25] == pytest.approx(expected, abs=0.01)


def test_values_stay_between_minus_1_and_1_in_extreme_states() -> None:
    rng = random.Random(1)
    kept_as_is = {"sim_time_s", "afterburner", "lat", "lon"}
    names = [f.name for f in dataclasses.fields(AircraftState) if f.name not in kept_as_is]
    for _ in range(500):
        wild = {name: rng.uniform(-1e5, 1e5) for name in names}
        own = dataclasses.replace(BASE, **wild)  # type: ignore[arg-type]
        contact = Contact(
            id="T1",
            source="own",
            lat=rng.uniform(-60, 60),
            lon=rng.uniform(0, 170),
            alt_m=rng.uniform(-1e5, 1e5),
            age_s=rng.uniform(0, 1e4),
            error_m=rng.uniform(0, 1e5),
        )
        track = Track(contact, rng.uniform(-1e5, 1e5))
        goal = Goal(*(rng.uniform(-1e6, 1e6) for _ in range(6)))
        observation = build_observation(own, goal, (5, -5, 0), Tracks(track, track), AREA)
        assert observation.shape == (OBSERVATION_SIZE,)
        assert np.all(np.abs(observation) <= 1)


def observe(scenario: Scenario, seconds: float) -> dict[AircraftId, list[ObservationVector]]:
    """What both jets see 10 times a second while they fly to a target of their own."""
    world = World(scenario)
    sensors = Sensors(scenario, 42, load_sensor_config())
    config = load_config()
    targets: dict[AircraftId, Target] = {"A": Target(7400, 60, 260), "B": Target(6600, 300, 240)}
    pilots = {name: FlightController(config, t) for name, t in world.trim_throttles.items()}
    seen: dict[AircraftId, list[ObservationVector]] = {name: [] for name in pilots}
    for _ in range(round(seconds * 120)):
        states = world.states
        sensors.update(world.steps, states)
        if world.steps % 12 == 0:
            for name in pilots:
                goal = hold_goal(targets[name])
                tracks = sensors.tracks(name)
                seen[name].append(
                    build_observation(states[name], goal, NO_ACTION, tracks, scenario.map)
                )
        world.step(
            {
                name: pilot.step(targets[name], states[name]).controls
                for name, pilot in pilots.items()
            }
        )
    return seen


@pytest.mark.parametrize("preset_id", PRESET_IDS)
def test_always_42_values_in_every_preset(preset_id: str) -> None:
    for observations in observe(load_preset(preset_id).scenario, 20).values():
        assert len(observations) == 200
        for observation in observations:
            assert observation.shape == (42,)
            assert observation.dtype == np.float32
            assert np.all(np.isfinite(observation))
            assert np.all(np.abs(observation) <= 1)


# The leak test (PROJECT.md section 21)


def move_b(scenario: Scenario, **changes: float) -> Scenario:
    a, b = scenario.aircraft
    moved = b.model_copy(update={"start": b.start.model_copy(update=changes)})
    return scenario.model_copy(update={"aircraft": (a, moved)})


HIDDEN_MOVE = {"lat": 15.9, "lon": 89.3, "alt_m": 5500.0, "heading_deg": 200.0, "speed_mps": 230.0}


@pytest.mark.parametrize("preset_id", ["preset_1", "preset_3", "preset_4", "preset_5", "preset_6"])
def test_moving_an_undetected_jet_changes_nothing(preset_id: str) -> None:
    scenario = load_preset(preset_id).scenario
    before, after = observe(scenario, 30), observe(move_b(scenario, **HIDDEN_MOVE), 30)
    assert not any(observation[26:].any() for observation in before["A"])  # B is really unseen
    assert np.array_equal(before["A"], after["A"])
    assert not np.array_equal(before["B"], after["B"])  # and B really moved


def test_moving_a_detected_jet_is_noticed() -> None:
    """The leak test would be worthless if the observation never changed."""
    scenario = load_preset("preset_2").scenario  # ship support without a limit for A
    before, after = observe(scenario, 5), observe(move_b(scenario, **HIDDEN_MOVE), 5)
    assert not np.array_equal(before["A"], after["A"])


def test_an_unseen_past_does_not_show_when_the_jet_appears() -> None:
    """B hides in two different places, then appears at the same place in both runs."""

    def run(hiding_km: float) -> list[ObservationVector]:
        hidden = with_b(place(at(270, hiding_km)))
        history = watch(PRESET_4, lambda step: hidden if step < 1000 else NEAR, 2400)
        return [
            build_observation(NEAR["A"], GOAL, NO_ACTION, tracks["A"], AREA) for tracks in history
        ]

    first, second = run(400), run(700)
    assert not first[999][26:].any()
    assert first[-1][26] == first[-1][34] == 1
    assert np.array_equal(first, second)


def test_the_true_movement_of_a_detected_jet_does_not_leak() -> None:
    changes = {"speed_mps": 111.0, "ground_speed_mps": 99.0, "heading_deg": 1.0, "climb_mps": 77.0}
    disguised = with_b(dataclasses.replace(NEAR["B"], **changes))  # type: ignore[arg-type]
    for honest, other in zip(
        watch(PRESET_4, NEAR, 600), watch(PRESET_4, disguised, 600), strict=True
    ):
        assert honest["A"] == other["A"]

"""Radar, ship support, sensor errors and jamming."""

import dataclasses
import math
import statistics
from collections.abc import Callable

import pytest
from pydantic import ValidationError

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Scenario
from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.scenarios.loader import load_preset
from aircraft.sensors.carrier import carrier_linked, carrier_sees
from aircraft.sensors.errors import (
    Sensor,
    SensorConfig,
    SensorQuality,
    Track,
    load_sensor_config,
)
from aircraft.sensors.radar import own_radar_sees
from aircraft.sensors.suite import Sensors, Tracks
from aircraft.simulation.geo import LatLon, destination, distance_m, to_local
from aircraft.simulation.jsbsim_engine import AircraftEngine, AircraftState, StartState
from aircraft.simulation.world import World

CONFIG = load_sensor_config()
STEPS_PER_S = 120
HERE = LatLon(15.0, 87.2)  # 99 km from the ship of preset 4, inside both of its limits
BASE = AircraftEngine("f16", StartState(15, 88, 7000, 90, 250), 3000).state
States = dict[AircraftId, AircraftState]


def place(where: LatLon, **changes: float) -> AircraftState:
    """A jet at 7,000 m, heading east with a level nose, unless changed."""
    values = {"alt_m": 7000.0, "heading_deg": 90.0, "pitch_deg": 0.0} | changes
    return dataclasses.replace(BASE, lat=where.lat, lon=where.lon, **values)  # type: ignore[arg-type]


def at(bearing: float, km: float, start: LatLon = HERE) -> LatLon:
    return destination(start, bearing, km * 1000)


def exact_config() -> SensorConfig:
    """Sensors without position errors, so that reports can be compared with the truth."""
    perfect = {"error_m": 0.0}
    return CONFIG.model_copy(
        update={
            "own": CONFIG.own.model_copy(update=perfect),
            "carrier": CONFIG.carrier.model_copy(update=perfect),
        }
    )


def watch(
    scenario: Scenario,
    states: States | Callable[[int], States],
    last_step: int,
    seed: int = 1,
    config: SensorConfig = CONFIG,
) -> list[dict[AircraftId, Tracks]]:
    """What every jet knows at each step from 0 to last_step."""
    sensors = Sensors(scenario, seed, config)
    history = []
    for step in range(last_step + 1):
        sensors.update(step, states(step) if callable(states) else states)
        history.append({jet.id: sensors.tracks(jet.id) for jet in scenario.aircraft})
    return history


# Own radar: range and cone


@pytest.mark.parametrize(("km", "seen"), [(79.9, True), (80.1, False), (0, True)])
def test_own_radar_range(km: float, seen: bool) -> None:
    assert own_radar_sees(place(HERE), place(at(90, km)), 80, 120) == seen


def test_own_radar_range_includes_height() -> None:
    there = at(90, 79.9)
    assert not own_radar_sees(place(HERE), place(there, alt_m=12_000), 80, 120)


@pytest.mark.parametrize(
    ("heading", "bearing", "fov", "seen"),
    [
        (90, 90, 120, True),
        (90, 149.9, 120, True),
        (90, 150.1, 120, False),
        (90, 30.1, 120, True),
        (90, 29.9, 120, False),
        (350, 49.9, 120, True),  # across north
        (350, 50.1, 120, False),
        (90, 270, 120, False),  # straight behind
        (90, 270, 360, True),  # sees all around
        (90, 90.4, 1, True),
        (90, 90.6, 1, False),
    ],
)
def test_own_radar_cone(heading: float, bearing: float, fov: float, seen: bool) -> None:
    own = place(HERE, heading_deg=heading)
    assert own_radar_sees(own, place(at(bearing, 50)), 80, fov) == seen


@pytest.mark.parametrize(
    ("height_change", "pitch", "seen"),
    [
        (5700, 0, True),  # 29.7 degrees above the nose, half of the cone is 30
        (5850, 0, False),  # 30.3 degrees
        (5850, 10, True),  # the nose points up as well
        (0, 29.9, True),
        (0, 30.1, False),  # the nose points up, away from a target at the same height
    ],
)
def test_own_radar_cone_is_3d(height_change: float, pitch: float, seen: bool) -> None:
    own = place(HERE, pitch_deg=pitch)
    target = place(at(90, 10), alt_m=7000 + height_change)
    assert own_radar_sees(own, target, 80, 60) == seen


# Carrier: coverage and data link

PRESET_4 = load_preset("preset_4").scenario
SHIP = PRESET_4.carriers[0]
SHIP_PLACE = LatLon(SHIP.lat, SHIP.lon)
UNLIMITED = load_preset("preset_2").scenario.carriers[0]


@pytest.mark.parametrize(("km", "inside"), [(149.9, True), (150.1, False)])
def test_carrier_coverage(km: float, inside: bool) -> None:
    assert carrier_sees(SHIP, place(at(45, km, SHIP_PLACE))) == inside


@pytest.mark.parametrize(("km", "inside"), [(199.9, True), (200.1, False)])
def test_data_link(km: float, inside: bool) -> None:
    assert carrier_linked(SHIP, place(at(45, km, SHIP_PLACE))) == inside


def test_null_means_no_limit() -> None:
    far = place(at(45, 5000, SHIP_PLACE))
    assert carrier_sees(UNLIMITED, far)
    assert carrier_linked(UNLIMITED, far)


@pytest.mark.parametrize(
    ("own_km", "target_km", "contact"),
    [(199.9, 149.9, True), (200.1, 149.9, False), (199.9, 150.1, False), (200.1, 150.1, False)],
)
def test_ship_support_needs_both_coverage_and_data_link(
    own_km: float, target_km: float, contact: bool
) -> None:
    states: States = {
        "A": place(at(80, own_km, SHIP_PLACE)),  # flies east, away from the target
        "B": place(at(20, target_km, SHIP_PLACE)),
    }
    tracks = watch(PRESET_4, states, 60)[-1]
    assert (tracks["A"].carrier is not None) == contact
    assert tracks["A"].own is None
    assert tracks["B"] == Tracks(None, None)


# Time: update rate, delay, age and dropped contacts

NEAR: States = {"A": place(HERE), "B": place(at(90, 30))}


def with_b(b: AircraftState) -> States:
    """Jet A as in NEAR, and another jet B."""
    return {"A": NEAR["A"], "B": b}


def ages(history: list[dict[AircraftId, Tracks]], source: str) -> list[float | None]:
    tracks: list[Track | None] = [getattr(tracks["A"], source) for tracks in history]
    return [None if track is None else track.contact.age_s for track in tracks]


def test_own_radar_reports_every_second_without_delay() -> None:
    age = ages(watch(PRESET_4, NEAR, 240), "own")
    assert age[0] == age[120] == age[240] == 0
    assert age[119] == pytest.approx(119 / 120)


def test_carrier_reports_every_two_seconds_after_half_a_second() -> None:
    history = watch(PRESET_4, NEAR, 300)
    age = ages(history, "carrier")
    assert age[59] is None
    assert age[60] == 0.5
    assert age[299] == pytest.approx(2.5, abs=0.01)
    assert age[300] == 0.5


def test_a_delayed_report_shows_the_old_position() -> None:
    def moving(step: int) -> States:
        return with_b(place(at(90, 30 + 0.25 * step / STEPS_PER_S)))

    track = watch(PRESET_4, moving, 300, config=exact_config())[-1]["A"].carrier
    assert track is not None
    reported = LatLon(track.contact.lat, track.contact.lon)
    # Measured at step 240, delivered at step 300: half a second behind the truth.
    assert distance_m(HERE, reported) == pytest.approx(30_500, abs=0.01)


@pytest.mark.parametrize(("source", "last_report"), [("own", 0), ("carrier", 0)])
def test_contact_is_dropped_after_ten_seconds(source: str, last_report: int) -> None:
    gone = with_b(place(at(0, 1000)))
    age = ages(watch(PRESET_4, lambda step: NEAR if step == 0 else gone, 1210), source)
    assert age[last_report + 1200] == 10
    assert age[last_report + 1201] is None


# Errors and jamming


def errors_m(jammed: bool, source: str) -> tuple[list[float], list[float], list[float], float]:
    """East, north and height errors of many reports, and the share of missed updates."""
    preset = load_preset("preset_6" if jammed else "preset_4").scenario
    sensors = Sensors(preset, 5, CONFIG)
    east, north, up = [], [], []
    target = NEAR["B"]
    updates = 3000
    every = 120 if source == "own" else 240
    for number in range(updates):
        step = number * every
        sensors.update(step, NEAR)
        if source == "carrier":
            step += 60
            sensors.update(step, NEAR)
        track = getattr(sensors.tracks("A"), source)
        if track is None or track.contact.age_s > 0.5:
            continue  # missed: only an older report is left
        contact = track.contact
        local = to_local(LatLon(target.lat, target.lon), LatLon(contact.lat, contact.lon))
        east.append(local.east_m)
        north.append(local.north_m)
        up.append(contact.alt_m - target.alt_m)
    return east, north, up, 1 - len(east) / updates


@pytest.mark.parametrize(
    ("jammed", "source", "error_m", "missed"),
    [(False, "own", 100, 0), (False, "carrier", 400, 0), (True, "own", 500, 0.3)],
)
def test_error_size_and_missed_updates(
    jammed: bool, source: str, error_m: float, missed: float
) -> None:
    *axes, missed_share = errors_m(jammed, source)
    for errors in axes:
        assert statistics.stdev(errors) == pytest.approx(error_m, rel=0.06)
        assert statistics.mean(errors) == pytest.approx(0, abs=error_m * 0.08)
    assert missed_share == pytest.approx(missed, abs=0.03)


def test_contact_says_how_large_its_error_is() -> None:
    tracks = watch(PRESET_4, NEAR, 60)[-1]["A"]
    assert [(c.source, c.error_m) for c in tracks.contacts] == [("own", 100), ("carrier", 400)]
    jammed = watch(load_preset("preset_6").scenario, NEAR, 600)[-1]["A"]
    assert [(c.source, c.error_m) for c in jammed.contacts] == [("own", 500)]


@pytest.mark.parametrize(("km", "seen"), [(59.9, True), (60.1, False)])
def test_jamming_halves_the_range(km: float, seen: bool) -> None:
    states = with_b(place(at(90, km)))
    history = watch(load_preset("preset_6").scenario, states, 1200)
    assert any(tracks["A"].own for tracks in history) == seen
    normal = watch(load_preset("preset_1").scenario, states, 0)
    assert normal[0]["A"].own is not None


# Closing speed


def approaching(step: int) -> States:
    """B comes closer by 500 m every second."""
    return with_b(place(at(90, 60 - 0.5 * step / STEPS_PER_S)))


def closing(config: SensorConfig, step: int, source: str) -> float:
    track = getattr(watch(PRESET_4, approaching, step, config=config)[-1]["A"], source)
    assert track is not None
    return float(track.closing_speed_mps)


def test_closing_speed_is_zero_until_two_reports_exist() -> None:
    assert closing(CONFIG, 119, "own") == 0
    assert closing(exact_config(), 120, "own") == pytest.approx(500, abs=0.1)
    assert closing(CONFIG, 299, "carrier") == 0
    assert closing(exact_config(), 300, "carrier") == pytest.approx(500, abs=0.1)


def test_closing_speed_with_errors_is_close_after_ten_seconds() -> None:
    assert closing(CONFIG, 1200, "own") == pytest.approx(500, abs=40)
    assert closing(CONFIG, 1200, "carrier") == pytest.approx(500, abs=200)


def test_closing_speed_is_negative_when_moving_apart() -> None:
    def leaving(step: int) -> States:
        return with_b(place(at(90, 20 + 0.3 * step / STEPS_PER_S)))

    track = watch(PRESET_4, leaving, 600, config=exact_config())[-1]["A"].own
    assert track is not None
    assert track.closing_speed_mps == pytest.approx(-300, abs=0.1)


def test_closing_speed_ignores_the_true_speed_of_the_target() -> None:
    """The target reports another speed, heading and climb rate, but is in the same places."""
    disguise = {"speed_mps": 10.0, "ground_speed_mps": 10.0, "heading_deg": 3.0, "climb_mps": 90.0}

    def disguised(step: int) -> States:
        states = approaching(step)
        return with_b(dataclasses.replace(states["B"], **disguise))  # type: ignore[arg-type]

    honest = [tracks["A"] for tracks in watch(PRESET_4, approaching, 600)]
    assert honest == [tracks["A"] for tracks in watch(PRESET_4, disguised, 600)]


# Random numbers


def test_same_seed_same_contacts() -> None:
    assert watch(PRESET_4, NEAR, 600, seed=3) == watch(PRESET_4, NEAR, 600, seed=3)
    assert watch(PRESET_4, NEAR, 0, seed=3) != watch(PRESET_4, NEAR, 0, seed=4)


def test_every_sensor_has_its_own_random_numbers() -> None:
    head_on = with_b(place(at(90, 30), heading_deg=270))
    both = [tracks["A"].own for tracks in watch(PRESET_4, head_on, 600)]
    alone = [tracks["A"].own for tracks in watch(load_preset("preset_1").scenario, head_on, 600)]
    assert both == alone  # adding a carrier does not change the jet's own radar

    first = watch(PRESET_4, head_on, 0)[0]
    a, b = first["A"].own, first["B"].own
    assert a is not None
    assert b is not None
    assert a.contact.alt_m != b.contact.alt_m


@pytest.mark.parametrize("preset_id", ["preset_4", "preset_6"])
def test_what_happened_before_does_not_change_later_errors(preset_id: str) -> None:
    """Seen or unseen for the first 20 s, later reports must be the same."""
    scenario = load_preset(preset_id).scenario
    unseen = with_b(place(at(270, 900)))
    seen_history = watch(scenario, NEAR, 4800)
    unseen_history = watch(scenario, lambda s: unseen if s < 2400 else NEAR, 4800)
    assert unseen_history[2300]["A"].contacts == ()
    assert seen_history[3700:] == unseen_history[3700:]  # older reports are forgotten by then


def test_missing_values_in_the_config_are_rejected() -> None:
    with pytest.raises(ValidationError, match="error_m"):
        SensorQuality.model_validate({"update_every_s": 1, "delay_s": 0})
    with pytest.raises(ValidationError, match="update_every_s"):
        SensorQuality.model_validate({"update_every_s": 0, "delay_s": 0, "error_m": 1})


def test_a_single_jet_detects_nothing() -> None:
    alone = PRESET_4.model_copy(update={"aircraft": PRESET_4.aircraft[:1]})
    assert watch(alone, {"A": NEAR["A"]}, 300)[-1]["A"] == Tracks(None, None)


def test_a_sensor_draws_the_same_numbers_seen_or_not() -> None:
    def next_number(seen: AircraftState | None) -> float:
        sensor = Sensor("own", CONFIG.own, 0.3, 10, "stream")
        for step in range(5):
            sensor.measure(step, NEAR["A"], seen)
        return sensor._random.random()

    assert next_number(None) == next_number(NEAR["B"])


# The six presets, with both jets holding their start height, heading and speed


@dataclasses.dataclass(frozen=True)
class Flight:
    """When each thing was true during one preset flight, in seconds."""

    contact_s: dict[tuple[str, str], list[float]]
    covered_s: list[float]
    linked_s: list[float]


def fly_preset(preset_id: str, seconds: float) -> Flight:
    scenario = load_preset(preset_id).scenario
    world = World(scenario)
    sensors = Sensors(scenario, 42, CONFIG)
    config = load_config()
    pilots = {
        jet.id: (
            FlightController(config, world.trim_throttles[jet.id]),
            Target(jet.start.alt_m, jet.start.heading_deg, jet.start.speed_mps),
        )
        for jet in scenario.aircraft
    }
    flight = Flight({(jet, source): [] for jet in "AB" for source in ("own", "carrier")}, [], [])
    for _ in range(round(seconds * STEPS_PER_S)):
        states = world.states
        sensors.update(world.steps, states)
        if world.steps % 12 == 0:
            for jet in scenario.aircraft:
                for contact in sensors.tracks(jet.id).contacts:
                    flight.contact_s[jet.id, contact.source].append(world.sim_time_s)
            for ship in scenario.carriers:
                supported: AircraftId = "A" if ship.supports == "A" else "B"
                other: AircraftId = "B" if supported == "A" else "A"
                if carrier_linked(ship, states[supported]):
                    flight.linked_s.append(world.sim_time_s)
                if carrier_sees(ship, states[other]):
                    flight.covered_s.append(world.sim_time_s)
        world.step(
            {
                name: pilot.step(target, states[name]).controls
                for name, (pilot, target) in pilots.items()
            }
        )
    return flight


@pytest.mark.slow
@pytest.mark.parametrize(("preset_id", "helped"), [("preset_4", "A"), ("preset_5", "B")])
def test_limited_carrier_presets(preset_id: str, helped: str) -> None:
    flight = fly_preset(preset_id, 630)
    enters, link_lost = flight.covered_s[0], flight.linked_s[-1]
    assert flight.linked_s[0] == 0
    assert 570 < enters < 590
    assert 600 < link_lost < 615

    contact = flight.contact_s[helped, "carrier"]
    # The next measurement is up to 2 s away, and the report takes 0.5 s.
    assert enters + 0.5 <= contact[0] <= enters + 2.6
    # The last report is at most 2 s older than the loss, and is kept for 10 s.
    assert link_lost + 7.9 <= contact[-1] <= link_lost + 10.1
    assert not flight.contact_s["B" if helped == "A" else "A", "carrier"]
    # On these start courses each jet also sees the other with its own radar for about a minute.
    for jet in ("A", "B"):
        own = flight.contact_s[jet, "own"]
        assert 180 < own[0] < 186
        assert 248 < own[-1] < 255


@pytest.mark.parametrize(("preset_id", "helped"), [("preset_2", "A"), ("preset_3", "B")])
def test_unlimited_carrier_presets(preset_id: str, helped: str) -> None:
    flight = fly_preset(preset_id, 60)
    contact = flight.contact_s[helped, "carrier"]
    assert contact[0] == 0.5
    assert len(contact) == 595  # without a gap until the end
    assert not any(times for key, times in flight.contact_s.items() if key != (helped, "carrier"))


@pytest.mark.parametrize("preset_id", ["preset_1", "preset_6"])
def test_presets_without_a_carrier(preset_id: str) -> None:
    assert not any(fly_preset(preset_id, 20).contact_s.values())
    # Head-on and 70 km apart: inside the normal range of 120 km, outside the jammed 60 km.
    head_on = with_b(place(at(90, 70), heading_deg=270))
    last = watch(load_preset(preset_id).scenario, head_on, 600)[-1]
    for tracks in last.values():
        assert tracks.carrier is None
        assert (tracks.own is None) == (preset_id == "preset_6")


def test_errors_never_make_a_position_impossible() -> None:
    history = watch(PRESET_4, NEAR, 1200)
    for tracks in history[::60]:
        for contact in tracks["A"].contacts:
            assert math.isfinite(contact.lat + contact.lon + contact.alt_m)
            assert distance_m(at(90, 30), LatLon(contact.lat, contact.lon)) < 6 * contact.error_m

"""The rules pilot: finishes courses, recovers from misses, keeps clear, and sees nothing hidden."""

import dataclasses

import pytest

from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Contact, Snapshot
from aircraft.evaluation.evaluate import VALIDATION_SEEDS, fly_baseline, summary
from aircraft.pilots.base import Observation
from aircraft.pilots.rules import TUNED_FILE, RulesPilot, load_rules_config
from aircraft.rl.observation import Goal
from aircraft.scenarios.loader import load_preset
from aircraft.sensors.errors import Track
from aircraft.sensors.suite import Tracks
from aircraft.simulation.geo import LatLon, bearing_deg
from tests.races import CENTRE, at, fly, head_on, names, race, rules, start, waypoint
from tests.test_sensors import place

NOTHING = Tracks(None, None)
GOAL = Goal(90, 40_000, 7000, 250, 1.0, 0)
AREA = head_on().map


@pytest.mark.slow
def test_finishes_at_least_9_of_10_calm_courses() -> None:
    """Also proves that flights can run in separate processes on Windows and Linux."""
    results = list(fly_baseline(range(10), 4, calm_air=True, afterburner_settings=(True,)))
    assert len(results) == 10
    assert sum(r.reason == "all_finished" for r in results) >= 9
    assert all(r.reason != "crashed" for r in results)
    assert "10" in summary(results)


def test_validation_seeds_are_the_ones_in_project_md() -> None:
    assert (VALIDATION_SEEDS[0], VALIDATION_SEEDS[-1], len(VALIDATION_SEEDS)) == (
        1_000_000,
        1_000_099,
        100,
    )


def test_the_tuned_pilot_differs_only_in_its_speed() -> None:
    normal, tuned = load_rules_config(), load_rules_config(TUNED_FILE)
    assert tuned.speed_mps == 255
    assert tuned.model_copy(update={"speed_mps": None}) == normal
    observation = Observation(place(CENTRE), GOAL, NOTHING, AREA)
    assert RulesPilot(tuned).decide(observation).speed_mps == 255
    assert RulesPilot(normal).decide(observation).speed_mps == GOAL.speed_mps


# Waypoints that cannot be reached by simply turning towards them


@pytest.mark.parametrize(
    ("bearing", "km"),
    [(0, 2), (0, 4), (180, 4), (60, 4), (120, 4), (270, 2), (270, 6), (180, 9)],
)
def test_recovers_when_the_waypoint_is_inside_the_turning_circle(bearing: float, km: float) -> None:
    simulation, _ = fly(race([start(CENTRE, 90)], [[waypoint(at(bearing, km))]]))
    (jet,) = simulation.result.aircraft
    assert jet.finished
    assert jet.time_s < 200


@pytest.mark.parametrize("alt_m", [11_000, 2000])
def test_recovers_after_passing_a_waypoint_at_the_wrong_height(alt_m: float) -> None:
    """The jet cannot climb or descend this much in 10 km, so it must come back."""
    simulation, _ = fly(race([start(CENTRE, 90)], [[waypoint(at(90, 10), alt_m)]]))
    assert simulation.result.aircraft[0].finished


@pytest.mark.slow
@pytest.mark.parametrize("wind_from", [0, 90, 180, 270])
def test_recovers_in_very_strong_wind(wind_from: float) -> None:
    course = [waypoint(at(180, 3)), waypoint(at(90, 20)), waypoint(at(300, 12))]
    simulation, _ = fly(race([start(CENTRE, 90)], [course], wind=(60, wind_from)))
    assert simulation.result.aircraft[0].finished


# Keeping clear


def crossing() -> Scenario:
    """B comes from the right and would reach the same point at the same time."""
    b = at(180, 30, at(90, 30))
    return race(
        [start(CENTRE, 90), start(b, 0)],
        [[waypoint(at(90, 60))], [waypoint(at(0, 60, b))]],
    )


@pytest.mark.parametrize("scenario", [head_on(), crossing()], ids=["head-on", "crossing"])
def test_two_rules_pilots_keep_clear(scenario: Scenario) -> None:
    simulation, messages = fly(scenario)
    result = simulation.result
    assert result.reason == "all_finished"
    assert result.closest_distance_m is not None
    assert result.closest_distance_m > 900  # 500 m up and 500 m down
    assert not any(name == "crashed" for name, _ in names(messages))


def contact_at(bearing: float, km: float, alt_m: float = 7000) -> Tracks:
    where = at(bearing, km)
    contact = Contact(
        id="T1", source="own", lat=where.lat, lon=where.lon, alt_m=alt_m, age_s=0, error_m=100
    )
    return Tracks(Track(contact, 0), None)


@pytest.mark.parametrize(
    ("tracks", "alt_m"),
    [
        (NOTHING, 7000),
        (contact_at(90, 15.1), 7000),  # not close yet
        (contact_at(90, 14.9), 7500),  # in the east: up
        (contact_at(270, 14.9), 6500),  # in the west: down
        (contact_at(90, 14, 7250), 6500),  # clearly above: down
        (contact_at(270, 14, 6750), 7500),  # clearly below: up
    ],
)
def test_height_change_for_a_close_contact(tracks: Tracks, alt_m: float) -> None:
    target = rules().decide(Observation(place(CENTRE), GOAL, tracks, AREA))
    assert target.alt_m == alt_m


def test_returns_to_the_course_height_when_the_contact_is_clear() -> None:
    pilot = rules()

    def height(tracks: Tracks) -> float:
        return pilot.decide(Observation(place(CENTRE), GOAL, tracks, AREA)).alt_m

    assert height(contact_at(90, 14)) == 7500
    assert height(contact_at(90, 19)) == 7500  # not yet clear, so it does not change its mind
    assert height(contact_at(90, 21)) == 7000
    assert height(contact_at(90, 14)) == 7500
    assert height(NOTHING) == 7000


@pytest.mark.parametrize("bearing", [1, 45, 100, 179, 200, 300])
def test_two_jets_at_the_same_height_always_choose_opposite_sides(bearing: float) -> None:
    here, there = CENTRE, at(bearing, 10)
    back = bearing_deg(there, here)

    def height(own: LatLon, direction: float) -> float:
        other = at(direction, 10, own)
        contact = Contact(
            id="T1", source="own", lat=other.lat, lon=other.lon, alt_m=7000, age_s=0, error_m=100
        )
        tracks = Tracks(Track(contact, 0), None)
        return rules().decide(Observation(place(own), GOAL, tracks, AREA)).alt_m

    assert {height(here, bearing), height(there, back)} == {6500, 7500}


# Nothing hidden


def test_an_observation_has_no_place_for_the_true_world() -> None:
    fields = {field.name for field in dataclasses.fields(Observation)}
    assert fields == {"own", "goal", "tracks", "area", "previous_action"}
    assert Observation(place(CENTRE), GOAL, NOTHING, AREA).vector().shape == (42,)


def test_an_undetected_jet_does_not_change_the_flight_of_the_other() -> None:
    preset = load_preset("preset_6").scenario.model_copy(update={"time_limit_s": 40.0})
    a, b = preset.aircraft
    moved = b.model_copy(update={"start": start(LatLon(15.9, 89.3), 200, 5500, 230)})
    paths = []
    for scenario in (preset, preset.model_copy(update={"aircraft": (a, moved)})):
        _, messages = fly(scenario)
        paths.append([m.aircraft[0] for m in messages if isinstance(m, Snapshot)])
    assert paths[0] == paths[1]

"""Scenario rules, presets and the generator."""

import copy
import json
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from aircraft.contracts.scenario import Scenario
from aircraft.scenarios.generator import generate_scenario, load_generator_config
from aircraft.scenarios.loader import (
    PRESET_FOLDER,
    PRESET_IDS,
    ScenarioError,
    load_preset,
    load_scenario,
    parse_scenario,
)
from aircraft.scenarios.validator import Problem, validate
from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.world import World
from tests.test_contracts import EXAMPLES

PRESET_4 = json.loads((PRESET_FOLDER / "preset_4.json").read_text(encoding="utf-8"))
CARRIER = PRESET_4["carriers"][0]
WAYPOINT = PRESET_4["task"]["courses"]["A"][0]


def changed(changes: dict[str, Any]) -> str:
    """Preset 4 as JSON text, with some values replaced. Keys look like "aircraft.0.fuel_kg"."""
    scenario = copy.deepcopy(PRESET_4)
    for path, value in changes.items():
        *parents, last = [int(part) if part.isdigit() else part for part in path.split(".")]
        place = scenario
        for part in parents:
            place = place[part]
        place[last] = value
    return json.dumps(scenario)


def errors_of(text: str) -> tuple[Problem, ...]:
    with pytest.raises(ScenarioError) as caught:
        parse_scenario(text)
    return caught.value.errors


START_A, START_B = "aircraft.0.start", "aircraft.1.start"

# Every rule in the section 8.1 table: what still passes, then what fails and where.


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {f"{START_A}.lat": 13.66},  # the southern edge is at 13.64
        {"carriers.0.lon": 86.16},  # the western edge is at 86.14
        {"task.courses.A.4.lon": 89.84},
        {"aircraft.0.fuel_kg": 1},
        {"aircraft.0.fuel_kg": 3162},
        {"aircraft.0.radar.range_km": 0.1},
        {"aircraft.0.radar.fov_deg": 1},
        {"aircraft.0.radar.fov_deg": 360},
        {"carriers.0.supports": "B"},
        {"carriers": [CARRIER, CARRIER | {"id": "C2", "supports": "B"}]},
        {"carriers": []},
        {"task.courses.A": [WAYPOINT]},
        {f"{START_A}.alt_m": 1000},
        {f"{START_A}.alt_m": 12_000},
        {f"{START_A}.speed_mps": 150},
        {f"{START_A}.speed_mps": 350},
        {f"{START_B}.lat": 14.6, f"{START_B}.lon": 87.247},  # 5.06 km apart
        {f"{START_A}.alt_m": 12_000, f"{START_A}.speed_mps": 160},  # can just be trimmed
    ],
)
def test_allowed_values(changes: dict[str, Any]) -> None:
    parse_scenario(changed(changes))


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({f"{START_A}.lat": 13.62}, "aircraft[0].start.lat", "inside the map"),
        ({f"{START_B}.lon": 89.9}, "aircraft[1].start.lon", "inside the map"),
        ({"carriers.0.lon": 86.12}, "carriers[0].lon", "inside the map"),
        ({"carriers.0.lat": 17}, "carriers[0].lat", "inside the map"),
        ({"task.courses.A.4.lon": 89.9}, "task.courses.A[4].lon", "inside the map"),
        ({"aircraft.0.fuel_kg": 0}, "aircraft[0].fuel_kg", "at most 3162 kg"),
        ({"aircraft.1.fuel_kg": 3163}, "aircraft[1].fuel_kg", "at most 3162 kg"),
        ({"aircraft.0.radar.range_km": 0}, "aircraft[0].radar.range_km", "more than 0"),
        ({"aircraft.0.radar.fov_deg": 0.9}, "aircraft[0].radar.fov_deg", "1 to 360"),
        ({"aircraft.1.radar.fov_deg": 361}, "aircraft[1].radar.fov_deg", "1 to 360"),
        ({"carriers.0.supports": "C"}, "carriers[0].supports", "no aircraft 'C'"),
        (
            {"carriers": [CARRIER, CARRIER | {"id": "C2"}]},
            "carriers[1].supports",
            "already has a carrier",
        ),
        (
            {"carriers": [CARRIER, CARRIER | {"supports": "B"}]},
            "carriers[1].id",
            "Two carriers",
        ),
        ({"task.courses.A": []}, "task.courses.A", "at least one waypoint"),
        (
            {"task.courses": {"A": [WAYPOINT]}},
            "task.courses.B",
            "at least one waypoint",
        ),
        ({"task.courses.X": [WAYPOINT]}, "task.courses.X", "no aircraft 'X'"),
        ({f"{START_A}.alt_m": 999}, "aircraft[0].start.alt_m", "1000 to 12000"),
        ({f"{START_A}.alt_m": 12_001}, "aircraft[0].start.alt_m", "1000 to 12000"),
        ({f"{START_A}.speed_mps": 149}, "aircraft[0].start.speed_mps", "150 to 350"),
        ({f"{START_B}.speed_mps": 351}, "aircraft[1].start.speed_mps", "150 to 350"),
        (
            {f"{START_B}.lat": 14.6, f"{START_B}.lon": 87.245},  # 4.85 km apart
            "aircraft[1].start",
            "at least 5 km from aircraft A",
        ),
        ({"aircraft.1.id": "A", "task.courses": {"A": [WAYPOINT]}}, "aircraft[1].id", "Two"),
        (
            {f"{START_A}.alt_m": 12_000, f"{START_A}.speed_mps": 150},
            "aircraft[0].start",
            "no level flight for aircraft A at 12000 m and 150 m/s with 3000 kg of fuel",
        ),
    ],
)
def test_broken_rules_name_the_field(changes: dict[str, Any], field: str, message: str) -> None:
    (error,) = errors_of(changed(changes))
    assert error.field == field
    assert message in error.message


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"surprise": 1}, "surprise"),
        ({"aircraft.1.start.pitch_deg": 5}, "aircraft[1].start.pitch_deg"),
        ({"aircraft.1.fuel_kg": "3000"}, "aircraft[1].fuel_kg"),
        ({"aircraft.1.fuel_kg": float("nan")}, "aircraft[1].fuel_kg"),
        ({"aircraft.0.model": "f22"}, "aircraft[0].model"),
        ({"aircraft.0.start.heading_deg": 361}, "aircraft[0].start.heading_deg"),
        ({"environment.wind_mps": -1}, "environment.wind_mps"),
        ({"task.courses.B.2.lat": 91}, "task.courses.B[2].lat"),
        ({"version": 2}, "version"),
        ({"time_limit_s": 0}, "time_limit_s"),
        ({"aircraft": []}, "aircraft"),
    ],
)
def test_wrong_shape_names_the_field(changes: dict[str, Any], field: str) -> None:
    (error,) = errors_of(changed(changes))
    assert error.field == field


def test_all_errors_are_reported_together() -> None:
    errors = errors_of(
        changed({"aircraft.0.fuel_kg": 0, f"{START_B}.alt_m": 1, "carriers.0.lat": 0})
    )
    assert [error.field for error in errors] == [
        "carriers[0].lat",
        "aircraft[0].fuel_kg",
        "aircraft[1].start.alt_m",
    ]


def test_text_that_is_not_json() -> None:
    (error,) = errors_of("{ not json")
    assert error.field == "file"


# Warnings


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"carriers.0.radar_km": 420}, "carriers[0].radar_km", "no effect"),
        (
            {"task.courses.A.1": WAYPOINT | {"lon": 87.67}},  # 7.5 km after the first
            "task.courses.A[1]",
            "Only 7.5 km",
        ),
        (
            {
                f"{START_A}.alt_m": 9500,
                f"{START_A}.speed_mps": 300,
                "task.courses.A": [WAYPOINT],
            },  # safe at 9,000 m but not at 10,000 m
            "aircraft[0].start",
            "outside the safe range",
        ),
        (
            {"task.courses.A.2.alt_m": 500},
            "task.courses.A[2].alt_m",
            "500 m at 250 m/s is outside the safe range",
        ),
        (
            {f"{START_B}.speed_mps": 195, "task.courses.B.0.alt_m": 9000}
            | {f"task.courses.B.{i}.alt_m": 7000 for i in range(1, 5)},
            "task.courses.B[0].alt_m",
            "9000 m at 195 m/s",
        ),
    ],
)
def test_warnings_do_not_reject(changes: dict[str, Any], field: str, message: str) -> None:
    (warning,) = parse_scenario(changed(changes)).warnings
    assert warning.field == field
    assert message in warning.message


@pytest.mark.parametrize(
    "changes",
    [
        {"carriers.0.radar_km": 390},  # the farthest corner is 406 km away
        {"carriers.0.radar_km": None},  # "no limit" is a choice, not a mistake
        {"task.courses.A.1": WAYPOINT | {"lon": 87.68}},  # 8.6 km after the first
        {f"{START_A}.alt_m": 9000, f"{START_A}.speed_mps": 300},
        {f"{START_A}.alt_m": 12_000, "task.courses.A.0.alt_m": 11_000, f"{START_A}.speed_mps": 230},
    ],
)
def test_no_warning(changes: dict[str, Any]) -> None:
    assert parse_scenario(changed(changes)).warnings == ()


# Presets


@pytest.mark.parametrize(
    ("preset_id", "supports", "radar_km", "datalink_km", "jammed"),
    [
        ("preset_1", None, None, None, False),
        ("preset_2", "A", None, None, False),
        ("preset_3", "B", None, None, False),
        ("preset_4", "A", 150, 200, False),
        ("preset_5", "B", 150, 200, False),
        ("preset_6", None, None, None, True),
    ],
)
def test_presets_match_section_11(
    preset_id: str,
    supports: str | None,
    radar_km: float | None,
    datalink_km: float | None,
    jammed: bool,
) -> None:
    loaded = load_preset(preset_id)
    scenario = loaded.scenario
    assert loaded.warnings == ()
    assert [aircraft.radar.jammed for aircraft in scenario.aircraft] == [jammed, jammed]
    assert [aircraft.label for aircraft in scenario.aircraft] == [
        "Indian aircraft",
        "Pakistani aircraft",
    ]
    if supports is None:
        assert scenario.carriers == ()
    else:
        (carrier,) = scenario.carriers
        place = {"A": (14.2, 86.8), "B": (15.8, 89.2)}[supports]
        assert (carrier.lat, carrier.lon) == place
        assert carrier.supports == supports
        assert (carrier.radar_km, carrier.datalink_km) == (radar_km, datalink_km)
        assert carrier.label == "Radar support ship"


def test_presets_share_the_section_8_geometry() -> None:
    assert EXAMPLES[0] == PRESET_4
    example = Scenario.model_validate_json(json.dumps(PRESET_4))
    for preset_id in PRESET_IDS:
        scenario = load_preset(preset_id).scenario
        assert scenario.task == example.task
        assert scenario.map == example.map
        assert [a.start for a in scenario.aircraft] == [a.start for a in example.aircraft]


@pytest.mark.parametrize("preset_id", PRESET_IDS)
def test_both_courses_are_equally_long(preset_id: str) -> None:
    """Otherwise one jet wins only because it has less far to fly."""
    scenario = load_preset(preset_id).scenario
    lengths = []
    for jet in scenario.aircraft:
        course = scenario.task.courses[jet.id]
        places = [LatLon(point.lat, point.lon) for point in (jet.start, *course)]
        lengths.append(sum(distance_m(a, b) for a, b in pairwise(places)))
    assert lengths[0] == pytest.approx(lengths[1], abs=10)


def test_presets_1_and_6_differ_only_by_jamming() -> None:
    clear, jammed = (load_preset(name).scenario for name in ("preset_1", "preset_6"))
    assert [jet.radar.range_km for jet in clear.aircraft] == [120, 120]
    unjammed = tuple(
        jet.model_copy(update={"radar": jet.radar.model_copy(update={"jammed": False})})
        for jet in jammed.aircraft
    )
    assert jammed.model_copy(update={"aircraft": unjammed, "name": clear.name}) == clear


def test_presets_are_read_only() -> None:
    before = {path.name: path.read_bytes() for path in PRESET_FOLDER.iterdir()}
    assert sorted(before) == [f"{preset_id}.json" for preset_id in PRESET_IDS]
    for preset_id in PRESET_IDS:
        World(load_preset(preset_id).scenario)
    assert {path.name: path.read_bytes() for path in PRESET_FOLDER.iterdir()} == before


@pytest.mark.parametrize("bad", ["preset_7", "../presets/preset_1", ""])
def test_unknown_preset(bad: str) -> None:
    with pytest.raises(ValueError, match="Unknown preset"):
        load_preset(bad)


def test_file_saved_by_a_windows_editor(tmp_path: Path) -> None:
    path = tmp_path / "mine.json"
    path.write_text(json.dumps(PRESET_4), encoding="utf-8-sig")
    assert load_scenario(path).scenario == load_preset("preset_4").scenario


# Generator

GENERATOR = load_generator_config()
SEED_42 = (14.828282, 88.051814, 6100.0, 80.3, 264.2, 2515.0, 17.8, 14.735749, 88.861308, 5000.0)


def test_same_seed_gives_the_same_scenario() -> None:
    assert generate_scenario(7, GENERATOR) == generate_scenario(7, GENERATOR)
    assert generate_scenario(7, GENERATOR) != generate_scenario(8, GENERATOR)


def test_generated_scenarios_are_valid_and_in_range() -> None:
    low_high: dict[str, list[float]] = {"alt": [], "speed": [], "fuel": [], "wind": [], "leg": []}
    for seed in range(150):
        scenario = generate_scenario(seed, GENERATOR)
        report = validate(scenario)
        assert report.errors == ()
        assert report.warnings == ()
        (jet,) = scenario.aircraft
        low_high["alt"].append(jet.start.alt_m)
        low_high["speed"].append(jet.start.speed_mps)
        low_high["fuel"].append(jet.fuel_kg)
        low_high["wind"].append(scenario.environment.wind_mps)
        course = scenario.task.courses["A"]
        assert len(course) == 5
        places = [LatLon(jet.start.lat, jet.start.lon)] + [LatLon(w.lat, w.lon) for w in course]
        legs = [distance_m(a, b) for a, b in pairwise(places)]
        low_high["leg"] += legs
    limits = {
        "alt": (5000, 9000),
        "speed": (220, 280),
        "fuel": (1500, 3000),
        "wind": (0, 20),
        "leg": (14_999, 25_001),
    }
    for name, values in low_high.items():
        low, high = limits[name]
        assert low <= min(values) < low + 0.1 * (high - low)  # the whole range is really used
        assert high - 0.1 * (high - low) < max(values) <= high


def test_seed_42_never_changes() -> None:
    """If this fails, every seed now means something else and old results cannot be repeated."""
    scenario = generate_scenario(42, GENERATOR)
    (jet,) = scenario.aircraft
    last = scenario.task.courses["A"][-1]
    assert SEED_42 == (
        *(jet.start.lat, jet.start.lon, jet.start.alt_m, jet.start.heading_deg),
        *(jet.start.speed_mps, jet.fuel_kg, scenario.environment.wind_mps),
        *(last.lat, last.lon, last.alt_m),
    )

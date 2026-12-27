"""The run loop: waypoints, every event, every ending, fuel and winners."""

import dataclasses

import pytest

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event
from aircraft.contracts.recording import RunResult
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot
from aircraft.scenarios.loader import load_preset
from aircraft.simulation.events import Referee, load_event_config
from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.jsbsim_engine import AircraftEngine, AircraftState, Controls, EngineError
from aircraft.simulation.runner import Simulation
from tests.races import CENTRE, HoldPilot, at, fly, head_on, names, race, start, waypoint
from tests.test_sensors import place

NOBODY_SEES: dict[AircraftId, tuple[bool, bool]] = {"A": (False, False), "B": (False, False)}
States = dict[AircraftId, AircraftState]


def times(messages: list[Snapshot | Event], name: str) -> list[float]:
    return [m.sim_time_s for m in messages if isinstance(m, Event) and m.name == name]


# A whole race


def test_race_from_start_to_finish() -> None:
    """A has the shorter course and finishes first. B must still be able to finish."""
    scenario = race(
        [start(at(180, 40), 90), start(at(0, 40), 90)],
        [
            [waypoint(at(90, 10, at(180, 40)))],
            [waypoint(at(90, 10, at(0, 40))), waypoint(at(90, 30, at(0, 40)), 7300)],
        ],
    )
    simulation, messages = fly(scenario)
    result = simulation.result
    assert names(messages) == [
        ("waypoint_reached", "A"),
        ("course_finished", "A"),
        ("waypoint_reached", "B"),
        ("waypoint_reached", "B"),
        ("course_finished", "B"),
        ("run_ended", None),
    ]
    assert [m.waypoint for m in messages if isinstance(m, Event) and m.waypoint is not None] == [
        0,
        0,
        1,
    ]
    assert (result.reason, result.winner) == ("all_finished", "A")
    a, b = result.aircraft
    assert a.time_s == pytest.approx(9000 / 250, abs=0.5)  # 10 km minus the capture radius
    assert b.time_s > a.time_s
    assert result.sim_time_s == b.time_s

    # The finished jet stays in the world, near its last waypoint and at its height.
    last = messages[-2] if isinstance(messages[-2], Snapshot) else None
    snapshots = [m for m in messages if isinstance(m, Snapshot)]
    waiting = (last or snapshots[-1]).aircraft[0]
    assert waiting.waypoint == 1
    assert waiting.alt_m == pytest.approx(7000, abs=30)
    assert distance_m(LatLon(waiting.lat, waiting.lon), at(90, 10, at(180, 40))) < 30_000


def test_messages_are_in_time_order_and_regular() -> None:
    _, messages = fly(race([start(CENTRE, 90)], [[waypoint(at(90, 3))]]))
    moments = [message.sim_time_s for message in messages]
    assert moments == sorted(moments)
    snapshots = [m for m in messages if isinstance(m, Snapshot)]
    assert [s.seq for s in snapshots] == list(range(len(snapshots)))
    assert snapshots[30].sim_time_s == 1
    assert messages[-1].type == "event"


# Fuel


def test_fuel_per_leg_adds_up_to_the_total() -> None:
    scenario = race(
        [start(at(180, 40), 90), start(at(0, 40), 90)],
        [
            [waypoint(at(90, 10, at(180, 40)))],
            [waypoint(at(90, 10, at(0, 40))), waypoint(at(90, 25, at(0, 40)), 7500)],
        ],
    )
    simulation, messages = fly(scenario)
    for index, jet in enumerate(simulation.result.aircraft):
        assert sum(leg.fuel_kg for leg in jet.legs) == pytest.approx(jet.fuel_used_kg, abs=1e-9)
        assert sum(leg.time_s for leg in jet.legs) == pytest.approx(jet.time_s, abs=1e-9)
        assert all(leg.reached and leg.fuel_kg > 0 for leg in jet.legs)
        # Compared with what was really in the tanks when the jet finished.
        (at_finish,) = [
            m.aircraft[index].fuel_kg
            for m in messages
            if isinstance(m, Snapshot) and abs(m.sim_time_s - jet.time_s) < 1 / 60
        ][:1]
        assert 3000 - at_finish == pytest.approx(jet.fuel_used_kg, abs=0.05)


def test_an_unfinished_leg_is_counted_too() -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, 60))]], time_limit_s=20)
    simulation, messages = fly(scenario)
    (jet,) = simulation.result.aircraft
    assert [leg.reached for leg in jet.legs] == [False]
    last = [m for m in messages if isinstance(m, Snapshot)][-1]
    assert jet.fuel_used_kg == pytest.approx(3000 - last.aircraft[0].fuel_kg, abs=0.002)


# Endings in real flights


def ending(scenario: Scenario) -> tuple[RunResult, list[tuple[str, str | None]]]:
    simulation, messages = fly(scenario, HoldPilot)
    assert names(messages)[-1] == ("run_ended", None)
    return simulation.result, names(messages)


FAR = [waypoint(at(0, 150))]


def test_time_limit() -> None:
    result, _ = ending(race([start(CENTRE, 90)], [FAR], time_limit_s=5))
    assert (result.reason, result.sim_time_s) == ("time_limit", 5)
    assert not result.aircraft[0].finished


def test_left_the_map() -> None:
    scenario = race([start(CENTRE, 90), start(at(180, 10), 0)], [FAR, FAR], map_km=30)
    result, events = ending(scenario)
    assert result.reason == "left_map"
    assert ("left_map", "A") in events
    assert result.sim_time_s == pytest.approx(15_000 / 250, abs=0.5)
    assert result.winner == "B"  # the only jet still flying


def test_out_of_fuel() -> None:
    result, events = ending(race([start(CENTRE, 90)], [FAR], fuel_kg=2))
    assert result.reason == "fuel_empty"
    assert events[:2] == [("fuel_low", "A"), ("fuel_empty", "A")]
    assert result.aircraft[0].fuel_used_kg == pytest.approx(2, abs=0.01)


def test_collision() -> None:
    """Two pilots that ignore their radar, flying straight at each other."""
    result, events = ending(head_on())
    assert (result.reason, result.winner) == ("collision", None)
    assert events[-4:] == [
        ("too_close", None),
        ("crashed", "A"),
        ("crashed", "B"),
        ("run_ended", None),
    ]
    assert result.closest_distance_m is not None
    assert result.closest_distance_m < 50


def test_simulation_error_keeps_the_last_valid_state(monkeypatch: pytest.MonkeyPatch) -> None:
    real_step = AircraftEngine.step

    def fails_after_one_second(engine: AircraftEngine, controls: Controls) -> AircraftState:
        if engine.state.sim_time_s >= 1:
            raise EngineError("broken")
        return real_step(engine, controls)

    monkeypatch.setattr(AircraftEngine, "step", fails_after_one_second)
    result, _ = ending(race([start(CENTRE, 90)], [FAR]))
    assert (result.reason, result.sim_time_s) == ("simulation_error", 1)


def test_contacts_come_and_go_in_a_real_flight() -> None:
    """The jets pass each other, so each sees the other in front and loses it behind."""
    simulation, messages = fly(head_on())
    events = names(messages)
    for jet in ("A", "B"):
        assert events.count(("contact_found", jet)) == 1
        assert events.count(("contact_lost", jet)) == 1
    for result in simulation.result.aircraft:
        found, lost = times(messages, "contact_found")[0], times(messages, "contact_lost")[0]
        assert result.own_contact_s == pytest.approx(lost - found, abs=1.1)
        assert result.carrier_contact_s == 0


# Rare events, with placed states


def watch(scenario: Scenario, history: list[States]) -> tuple[Referee, list[Event]]:
    """Show the referee one state every 0.1 s."""
    referee = Referee(scenario, history[0], load_event_config())
    events = []
    for number, states in enumerate(history):
        contacts = {name: (False, False) for name in states}
        events += referee.check(12 * (number + 1), states, contacts)
    return referee, events


def brief(events: list[Event]) -> list[tuple[str, str | None]]:
    return [(event.name, event.aircraft) for event in events]


TWO = race([start(CENTRE, 90), start(at(0, 50), 90)], [FAR, FAR])
OK: States = {"A": place(CENTRE), "B": place(at(0, 50))}


def changed(aircraft: AircraftId, **changes: float) -> States:
    return OK | {aircraft: dataclasses.replace(OK[aircraft], **changes)}  # type: ignore[arg-type]


def test_crash_into_the_sea() -> None:
    referee, events = watch(TWO, [OK, changed("B", alt_m=-1)])
    assert brief(events) == [("crashed", "B"), ("run_ended", None)]
    assert referee.result().reason == "crashed"
    assert referee.result().winner == "A"


@pytest.mark.parametrize("changes", [{"g": 9.1}, {"aoa_deg": 25.1}])
def test_limit_exceeded_is_reported_once_each_time(changes: dict[str, float]) -> None:
    over = changed("A", **changes)
    _, events = watch(TWO, [OK, over, over, OK, over])
    assert brief(events) == [("limit_exceeded", "A")] * 2
    assert watch(TWO, [changed("A", g=9.0, aoa_deg=25.0)])[1] == []


def test_carrier_link_lost_and_restored() -> None:
    preset = load_preset("preset_4").scenario
    ship = LatLon(preset.carriers[0].lat, preset.carriers[0].lon)
    near: States = {"A": place(at(80, 199, ship)), "B": OK["B"]}
    far: States = {"A": place(at(80, 201, ship)), "B": OK["B"]}
    _, events = watch(preset, [near, far, far, near])
    assert brief(events) == [("carrier_link_lost", "A"), ("carrier_link_restored", "A")]


def test_too_close_is_reported_once_for_each_meeting() -> None:
    def apart(metres: float) -> States:
        return OK | {"B": place(at(0, metres / 1000))}

    referee, events = watch(TWO, [apart(1001), apart(999), apart(500), apart(1001), apart(900)])
    assert brief(events) == [("too_close", None)] * 2
    referee.stop("time_limit")
    assert referee.result().closest_distance_m == pytest.approx(500, abs=0.1)


@pytest.mark.parametrize(("km", "reached"), [(0.999, True), (1.001, False)])
def test_waypoint_capture_radius(km: float, reached: bool) -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(at(90, km))]])
    _, events = watch(scenario, [{"A": place(CENTRE)}])
    assert (("waypoint_reached", "A") in brief(events)) == reached


def test_waypoint_capture_includes_height() -> None:
    scenario = race([start(CENTRE, 90)], [[waypoint(CENTRE, 8001)]])
    assert watch(scenario, [{"A": place(CENTRE)}])[1] == []


@pytest.mark.slow
def test_jamming_shortens_the_contact_in_preset_6() -> None:
    """Presets 1 and 6 are the same race, so only jamming can make this difference."""

    def own_contact_s(preset_id: str) -> list[float]:
        # Every own-radar contact of these races is over after 400 s.
        scenario = load_preset(preset_id).scenario.model_copy(update={"time_limit_s": 400.0})
        simulation, _ = fly(scenario, seed=42)
        return [jet.own_contact_s for jet in simulation.result.aircraft]

    for clear, jammed in zip(own_contact_s("preset_1"), own_contact_s("preset_6"), strict=True):
        assert 20 < jammed < clear / 2


# When one jet has finished

SHORT = race([start(CENTRE, 90), start(at(0, 50), 90)], [[waypoint(CENTRE)], FAR])


def test_problems_of_a_finished_jet_do_not_end_the_run() -> None:
    gone: States = {"A": dataclasses.replace(place(at(90, 210)), fuel_kg=0.0), "B": OK["B"]}
    referee, events = watch(SHORT, [OK, gone])
    assert ("left_map", "A") in brief(events)
    assert referee.end_reason is None
    # Its result is the one from the moment it finished.
    referee.stop("time_limit")
    a = referee.result().aircraft[0]
    assert a.finished
    assert a.time_s == 0.1
    assert a.fuel_used_kg == 0
    assert referee.result().winner == "A"


def test_finishing_first_beats_a_later_crash_of_the_other() -> None:
    referee, _ = watch(SHORT, [OK, changed("B", alt_m=-1)])
    assert (referee.end_reason, referee.result().winner) == ("crashed", "A")


def test_no_winner_when_nobody_finishes_or_both_finish_together() -> None:
    referee, _ = watch(TWO.model_copy(update={"time_limit_s": 0.1}), [OK])
    assert (referee.end_reason, referee.result().winner) == ("time_limit", None)
    both = race(
        [start(CENTRE, 90), start(at(0, 50), 90)], [[waypoint(CENTRE)], [waypoint(at(0, 50))]]
    )
    referee, _ = watch(both, [OK])
    assert (referee.end_reason, referee.result().winner) == ("all_finished", None)


def test_every_jet_needs_a_pilot() -> None:
    with pytest.raises(ValueError, match="Pilots are needed"):
        Simulation(TWO, {"A": HoldPilot()}, 1)

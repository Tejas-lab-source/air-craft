"""The quick race of page 3, and that a person can finish it with the arrow keys alone."""

import json
from pathlib import Path

import pytest

from aircraft.contracts.base import AircraftId
from aircraft.contracts.commands import AssistCommand
from aircraft.contracts.recording import AircraftResult, RunResult
from aircraft.pilots.human import HumanPilot
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.scenarios.loader import QUICK_RACE_ID, load_preset
from aircraft.simulation.geo import LatLon, bearing_deg, distance_m, shortest_turn
from aircraft.simulation.runner import Simulation

KEYS = json.loads((Path(__file__).parents[2] / "config" / "keyboard.v1.json").read_text("utf-8"))
"""The page reads the same file, so these keys do here what they do there."""


def test_both_courses_are_equal_and_nothing_is_warned_about() -> None:
    loaded = load_preset(QUICK_RACE_ID)
    assert loaded.warnings == ()
    lengths = {}
    for jet in loaded.scenario.aircraft:
        points = [jet.start, *loaded.scenario.task.courses[jet.id]]
        places = [LatLon(point.lat, point.lon) for point in points]
        lengths[jet.id] = sum(distance_m(places[i - 1], places[i]) for i in range(1, len(places)))
    assert lengths["A"] == pytest.approx(lengths["B"], abs=10)


class KeyboardPlayer:
    """Can only hold a key or release it, five times a second, like a person who looks at the
    guide on the screen. It never sends a number of its own."""

    def __init__(self, simulation: Simulation, human: HumanPilot, name: AircraftId) -> None:
        self._simulation, self._human, self._name = simulation, human, name
        self._course = load_preset(QUICK_RACE_ID).scenario.task.courses[name]
        self._sent = 0

    def look_and_press(self) -> None:
        jet = self._simulation.state(self._name)
        waypoint = self._course[min(self._waypoint(), len(self._course) - 1)]
        way = bearing_deg(LatLon(jet.lat, jet.lon), LatLon(waypoint.lat, waypoint.lon))
        turn = shortest_turn(jet.heading_deg, way)
        up = waypoint.alt_m - jet.alt_m
        # The jet needs time to level out, so a good player releases the key a little early.
        right = turn - 0.12 * jet.roll_deg > 3
        left = turn - 0.12 * jet.roll_deg < -3
        climb = up - 5 * jet.climb_mps > 60
        dive = up - 5 * jet.climb_mps < -60
        self._sent += 1
        self._human.receive(
            AssistCommand(
                type="assist",
                aircraft=self._name,
                input_seq=self._sent,
                bank_deg=KEYS["bank_deg"] * (right - left),
                climb_mps=KEYS["climb_mps"] * (climb - dive),
                speed_mps=250,
            )
        )

    def _waypoint(self) -> int:
        return self._simulation.referee.next_waypoint(self._name)


def race(player: AircraftId) -> tuple[RunResult, AircraftResult]:
    human, rules = HumanPilot(), RulesPilot(load_rules_config())
    pilots = {"A": human, "B": rules} if player == "A" else {"A": rules, "B": human}
    simulation = Simulation(load_preset(QUICK_RACE_ID).scenario, pilots, 1)  # type: ignore[arg-type]
    simulation.first_snapshot()
    keyboard = KeyboardPlayer(simulation, human, player)
    while simulation.end_reason is None:
        keyboard.look_and_press()
        for _ in range(24):
            if simulation.end_reason is None:
                simulation.step()
    result = simulation.result
    return result, next(jet for jet in result.aircraft if jet.id == player)


@pytest.mark.slow
@pytest.mark.parametrize("player", ["A", "B"])
def test_the_arrow_keys_alone_finish_the_quick_race(player: AircraftId) -> None:
    result, own = race(player)
    assert result.reason == "all_finished"
    assert own.waypoints_reached == own.waypoints_total == 5
    for jet in result.aircraft:
        assert 200 < jet.time_s < 300  # about four minutes, for a person and for the rules pilot

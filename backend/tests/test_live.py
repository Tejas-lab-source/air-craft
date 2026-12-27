"""The parts of a live run that need no server: filter, mailbox, pacing, human pilot."""

import asyncio
import json

import pytest

from aircraft.api.mailbox import Mailbox
from aircraft.api.view_filter import player_event, player_snapshot
from aircraft.contracts.commands import AssistCommand, ControlCommand
from aircraft.contracts.events import Event
from aircraft.contracts.snapshot import Snapshot
from aircraft.control.flight_controller import AssistTarget
from aircraft.pilots.human import HumanPilot
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.scenarios.loader import load_preset
from aircraft.simulation.jsbsim_engine import Controls
from aircraft.simulation.live import Pacer
from aircraft.simulation.runner import Simulation

SECRET = "must-never-reach-a-player"


def rules() -> RulesPilot:
    return RulesPilot(load_rules_config())


def first_snapshot() -> Snapshot:
    pilots = {"A": rules(), "B": rules()}
    return Simulation(load_preset("preset_4").scenario, pilots, 42).first_snapshot()  # type: ignore[arg-type]


# --- view filter


def test_a_player_gets_only_the_own_jet() -> None:
    full = first_snapshot()
    a, b = full.aircraft
    assert not b.contacts  # A is there, but nothing has found it
    text = player_snapshot(full, "B").model_dump_json()
    message = json.loads(text)
    assert set(message) == {"type", "version", "seq", "sim_time_s", "own", "contacts"}
    assert "mass_kg" not in message["own"]  # nobody has allowed it
    assert message["own"]["id"] == "B"
    assert message["contacts"] == []
    for number in (a.lat, a.lon, a.mass_kg):
        assert str(number) not in text


def test_a_recording_from_before_the_surfaces_still_opens() -> None:
    old = json.loads(first_snapshot().model_dump_json())
    for jet in old["aircraft"]:
        del jet["surfaces"]
    assert Snapshot.model_validate_json(json.dumps(old)).aircraft[0].surfaces is None


def test_a_new_field_stays_hidden() -> None:
    """The reason for an allowed list: nobody has to remember to remove a new field."""
    full = first_snapshot()
    jets = tuple(jet.model_copy(update={"new_field": SECRET}) for jet in full.aircraft)
    extended = full.model_copy(update={"aircraft": jets, "other_new_field": SECRET})
    assert SECRET not in player_snapshot(extended, "B").model_dump_json(warnings=False)


def test_a_player_hears_only_about_the_own_jet() -> None:
    def shown(name: str, aircraft: str | None) -> bool:
        event = Event.model_validate(
            {"type": "event", "sim_time_s": 1, "name": name, "aircraft": aircraft}
        )
        return player_event(event, "B") is not None

    assert shown("contact_found", "B")
    assert shown("run_ended", None)
    assert not shown("contact_found", "A")  # tells B that A has seen it
    assert not shown("crashed", "A")
    assert not shown("too_close", None)  # tells B that a jet is near
    assert not shown("too_close", "B")


# --- mailbox


def test_only_old_snapshots_are_dropped() -> None:
    async def scenario() -> list[str]:
        box = Mailbox()
        for number in range(1000):
            box.put_snapshot(f"snapshot {number}")
            if number % 250 == 0:
                box.put_important(f"event {number}")
        box.close()
        received = []
        while (text := await box.get()) is not None:
            received.append(text)
        return received

    expected = ["event 0", "event 250", "event 500", "event 750", "snapshot 999"]
    assert asyncio.run(scenario()) == expected


def test_the_final_status_stays_behind_the_last_snapshot() -> None:
    async def scenario() -> list[str | None]:
        box = Mailbox()
        box.put_snapshot("old")
        box.put_important("event")
        box.put_snapshot("last")
        box.put_important("stopped")
        box.close()
        return [await box.get() for _ in range(4)]

    assert asyncio.run(scenario()) == ["event", "last", "stopped", None]


# --- real time


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize("speed", [0.5, 1, 8])
def test_steps_follow_the_clock_and_not_the_sleeps(speed: float) -> None:
    clock = FakeClock()
    pacer = Pacer(speed, clock)
    total = 0
    for number in range(1000):
        clock.now += 0.001 + 0.018 * (number % 7) / 6  # sleeps of very different length
        total += pacer.due()
        assert not pacer.is_behind
    assert total == pytest.approx((clock.now - 100) * speed * 120, abs=1)


def test_a_long_backlog_is_dropped_and_reported() -> None:
    clock = FakeClock()
    pacer = Pacer(1, clock)
    clock.now += 10
    assert pacer.due() == 30  # 0.25 s, not 10 s
    assert pacer.is_behind
    clock.now += 0.105
    assert pacer.due() == 12
    assert not pacer.is_behind


# --- human pilot


def assist(number: int, bank: float) -> AssistCommand:
    return AssistCommand(
        type="assist", aircraft="B", input_seq=number, bank_deg=bank, climb_mps=0, speed_mps=250
    )


def fly_as_human(human: HumanPilot, simulation: Simulation, seconds: float) -> None:
    for _ in range(round(seconds * 120)):
        simulation.advance()


def human_race() -> tuple[HumanPilot, Simulation]:
    human = HumanPilot()
    scenario = load_preset("preset_4").scenario
    simulation = Simulation(scenario, {"A": rules(), "B": human}, 1, snapshot_steps=2)
    simulation.first_snapshot()
    return human, simulation


def test_the_jet_obeys_and_levels_after_silence() -> None:
    human, simulation = human_race()
    for number in range(1, 21):  # 2 s of holding the stick
        human.receive(assist(number, 40))
        fly_as_human(human, simulation, 0.1)
    assert simulation.state("B").roll_deg == pytest.approx(40, abs=5)
    fly_as_human(human, simulation, 6)
    assert simulation.state("B").roll_deg == pytest.approx(0, abs=1)


def test_silence_begins_after_half_a_second() -> None:
    human, simulation = human_race()
    human.receive(assist(1, 40))
    decisions = []
    for _ in range(90):
        decisions.append(human.decide(simulation.observation("B")))
        simulation.step()
    banks = [d.bank_deg for d in decisions if isinstance(d, AssistTarget)]
    assert banks[:60] == [40] * 60
    assert banks[62:] == [0] * 28


def test_an_overtaken_command_is_ignored() -> None:
    human, simulation = human_race()
    human.receive(assist(5, 20))
    human.receive(assist(4, -20))
    decision = human.decide(simulation.observation("B"))
    assert isinstance(decision, AssistTarget)
    assert decision.bank_deg == 20


@pytest.mark.parametrize("stick", ["pitch", "roll", "yaw"])
def test_direct_control_moves_the_right_way(stick: str) -> None:
    """Positive means nose up, right wing down and nose right."""
    results = {}
    for side in (-0.2, 0.2):
        human, simulation = human_race()
        values = {"pitch": 0.0, "roll": 0.0, "yaw": 0.0, stick: side}
        command = ControlCommand(type="control", aircraft="B", input_seq=1, throttle=0.3, **values)
        human.receive(command)
        assert isinstance(human.decide(simulation.observation("B")), Controls)
        fly_as_human(human, simulation, 0.4)
        state = simulation.state("B")
        results[side] = {
            "pitch": state.pitch_deg,
            "roll": state.roll_deg,
            "yaw": state.heading_deg,
        }[stick]
    assert results[0.2] > results[-0.2] + 0.1


@pytest.mark.parametrize("allowed", [True, False])
def test_flying_by_hand_obeys_the_afterburner_setting(allowed: bool) -> None:
    human = HumanPilot()
    scenario = load_preset("preset_4").scenario
    simulation = Simulation(scenario, {"A": rules(), "B": human}, 1, afterburner=allowed)
    simulation.first_snapshot()
    human.receive(
        ControlCommand(
            type="control", aircraft="B", input_seq=1, pitch=0, roll=0, yaw=0, throttle=1
        )
    )
    fly_as_human(human, simulation, 0.4)
    assert simulation.state("B").afterburner is allowed


def test_the_page_can_see_which_command_the_jet_follows() -> None:
    human, simulation = human_race()
    human.receive(assist(7, 20))
    message = next(m for m in simulation.advance() + simulation.advance() if m.type == "state")
    assert isinstance(message, Snapshot)
    assert player_snapshot(message, "B").own.input_seq == 7
    assert message.aircraft[0].input_seq is None  # the rules pilot has no keyboard

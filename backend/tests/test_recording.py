"""Recordings: exact repeats, replays, cut-off files and safe IDs."""

from pathlib import Path

import pytest

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event
from aircraft.contracts.recording import RunResult
from aircraft.contracts.run_request import PilotChoice, RulesPilotChoice
from aircraft.contracts.snapshot import Snapshot
from aircraft.recording.reader import read_recording
from aircraft.recording.recorder import Recorder, make_header
from aircraft.simulation.runner import Simulation
from aircraft.storage.files import recording_map_path, recording_path
from tests.races import head_on, rules

CHOICES: dict[AircraftId, PilotChoice] = {
    "A": RulesPilotChoice(type="rules"),
    "B": RulesPilotChoice(type="rules"),
}
Messages = tuple[Snapshot | Event, ...]


def record(run_id: str, folder: Path, seed: int = 7) -> tuple[Messages, RunResult]:
    scenario = head_on()
    simulation = Simulation(scenario, {"A": rules(), "B": rules()}, seed)
    messages = []
    with Recorder(make_header(run_id, scenario, CHOICES, seed, True), folder) as recorder:
        for message in simulation.messages():
            recorder.write(message)
            messages.append(message)
        recorder.finish(simulation.result)
    return tuple(messages), simulation.result


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Messages, RunResult]:
    folder = tmp_path_factory.mktemp("data")
    return folder, *record("race", folder)


def test_a_replay_equals_the_original_run(recorded: tuple[Path, Messages, RunResult]) -> None:
    folder, messages, result = recorded
    recording = read_recording("race", folder)
    assert recording.messages == messages
    assert recording.result == result
    header = recording.header
    assert header.scenario == head_on()
    assert (header.seed, header.afterburner, header.pilots) == (7, True, CHOICES)
    assert header.versions["jsbsim"] == "1.3.3"


def test_the_same_run_gives_exactly_the_same_file(
    recorded: tuple[Path, Messages, RunResult], tmp_path: Path
) -> None:
    folder, messages, result = recorded
    assert record("race", tmp_path) == (messages, result)
    assert (
        recording_path("race", tmp_path).read_bytes() == recording_path("race", folder).read_bytes()
    )


def test_another_seed_gives_other_contacts(
    recorded: tuple[Path, Messages, RunResult], tmp_path: Path
) -> None:
    assert record("race", tmp_path, seed=8)[0] != recorded[1]


@pytest.mark.parametrize("share", [0.05, 0.5, 0.9, 0.999])
def test_a_cut_off_file_still_opens(
    recorded: tuple[Path, Messages, RunResult], tmp_path: Path, share: float
) -> None:
    folder, messages, _ = recorded
    whole = recording_path("race", folder).read_bytes()
    path = recording_path("race", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(whole[: int(len(whole) * share)])

    recording = read_recording("race", tmp_path)
    count = len(recording.messages)
    assert recording.messages == messages[:count]
    assert count > len(messages) * share * 0.7
    assert recording.result is None


def test_a_run_that_fails_halfway_leaves_a_readable_file(tmp_path: Path) -> None:
    scenario = head_on()
    simulation = Simulation(scenario, {"A": rules(), "B": rules()}, 7)
    written = []
    with (
        pytest.raises(KeyboardInterrupt),
        Recorder(make_header("stopped", scenario, CHOICES, 7, True), tmp_path) as recorder,
    ):
        for message in simulation.messages():
            recorder.write(message)
            written.append(message)
            if message.sim_time_s >= 2:
                raise KeyboardInterrupt
    recording = read_recording("stopped", tmp_path)
    assert recording.messages == tuple(written)
    assert recording.result is None


def test_what_was_written_is_on_disk_while_the_run_goes_on(tmp_path: Path) -> None:
    """If the computer loses power, only about the last second is gone."""
    scenario = head_on()
    simulation = Simulation(scenario, {"A": rules(), "B": rules()}, 7)
    recorder = Recorder(make_header("live", scenario, CHOICES, 7, True), tmp_path)
    for number, message in enumerate(simulation.messages()):
        recorder.write(message)
        if number == 100:
            break
    on_disk = len(read_recording("live", tmp_path).messages)  # the file is still open
    recorder.__exit__(None, None, None)
    assert on_disk >= 100 - 30


@pytest.mark.parametrize("bad", ["../secret", "a/b", "a\\b", "", "x" * 65, "a.b", "name\n"])
def test_dangerous_ids_are_rejected(bad: str, tmp_path: Path) -> None:
    for function in (recording_path, recording_map_path):
        with pytest.raises(ValueError, match="not a valid ID"):
            function(bad, tmp_path)


def test_a_file_without_a_header_is_a_clear_error(tmp_path: Path) -> None:
    path = recording_path("empty", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="no header"):
        read_recording("empty", tmp_path)

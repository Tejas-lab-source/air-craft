"""One live run in its own process. It keeps to real time and listens to commands.

It talks to the API server through a pipe. The server reads the pipe all the time, so a slow
browser can never hold up the simulation.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path

from aircraft.contracts.base import AircraftId, Message
from aircraft.contracts.commands import (
    COMMAND,
    AssistCommand,
    ControlCommand,
    PauseCommand,
    ResumeCommand,
    SetSpeedCommand,
    StopCommand,
)
from aircraft.contracts.events import Event
from aircraft.contracts.live import FuelTotals, JetLegs, RunState, RunStatus
from aircraft.contracts.run_request import HumanPilotChoice, ModelPilotChoice, RunRequest
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot
from aircraft.pilots.base import Pilot
from aircraft.pilots.human import HumanPilot
from aircraft.pilots.model import ModelPilot
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.recording.recorder import Recorder, make_header
from aircraft.simulation.jsbsim_engine import DEFAULT_DT_S
from aircraft.simulation.runner import SNAPSHOT_STEPS, Simulation
from aircraft.storage.files import policy_file

MAX_BEHIND_S = 0.25  # PROJECT.md section 17.1
NAP_S = 0.002
SPECTATOR_RATE = 30  # snapshots per second of real time
PLAYER_SNAPSHOT_STEPS = 2  # 60 per second


@dataclass(frozen=True, slots=True)
class LiveJob:
    """What the new process needs. Plain values only."""

    run_id: str
    scenario_json: str
    request_json: str
    afterburner: bool
    data_folder: Path


class Pacer:
    """Tells from the clock how many steps are due, because no sleep is exactly as long as asked."""

    def __init__(self, speed: float, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._speed = speed
        self.is_behind = False
        self.restart()

    def restart(self) -> None:
        """Start counting now, for example after a pause."""
        self._start = self._clock()
        self._done = 0

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        self.restart()

    def due(self) -> int:
        """Steps to do now. A backlog that is too long is dropped and reported by `is_behind`."""
        elapsed = self._clock() - self._start
        due = int(elapsed * self._speed / DEFAULT_DT_S) - self._done
        allowed = int(MAX_BEHIND_S * self._speed / DEFAULT_DT_S)
        self.is_behind = due > allowed
        if self.is_behind:
            self.restart()
            return allowed
        self._done += due
        return due


def fly_live(job: LiveJob, server: Connection) -> None:
    """The main function of the process."""
    try:
        _LiveRun(job, server).run()
    except Exception as error:
        server.send(("failure", f"{type(error).__name__}: {error}"))
        raise


class _LiveRun:
    def __init__(self, job: LiveJob, server: Connection) -> None:
        self._server = server
        self._request = RunRequest.model_validate_json(job.request_json)
        scenario = Scenario.model_validate_json(job.scenario_json)
        self._humans: dict[AircraftId, HumanPilot] = {}
        pilots = {name: self._make_pilot(name, job.data_folder) for name in self._request.pilots}
        self._simulation = Simulation(
            scenario,
            pilots,
            self._request.seed,
            job.afterburner,
            snapshot_steps=PLAYER_SNAPSHOT_STEPS if self._humans else SNAPSHOT_STEPS,
        )
        header = make_header(
            job.run_id, scenario, self._request.pilots, self._request.seed, job.afterburner
        )
        self._recorder = Recorder(header, job.data_folder)
        self._pacer = Pacer(self._request.speed)
        self._speed = self._request.speed
        self._state: RunState = "starting"
        self._is_behind = False
        self._next_snapshot = 0.0

    def _make_pilot(self, name: AircraftId, data_folder: Path) -> Pilot:
        choice = self._request.pilots[name]
        if isinstance(choice, HumanPilotChoice):
            self._humans[name] = HumanPilot()
            return self._humans[name]
        if isinstance(choice, ModelPilotChoice):
            from aircraft.rl.network import load_network  # loads PyTorch, which takes seconds

            return ModelPilot(load_network(policy_file(choice.model_id, data_folder)))
        return RulesPilot(load_rules_config())

    def run(self) -> None:
        with self._recorder:
            self._send_fuel()
            self._tell(self._simulation.first_snapshot())
            # A race against a person begins when the person is there.
            self._set_state("waiting_for_player" if self._humans else "running")
            while self._simulation.end_reason is None:
                self._listen()
                if self._state == "running":
                    self._fly_due_steps()
                time.sleep(NAP_S)
            result = self._simulation.result
            self._recorder.finish(result)
        self._server.send(("result", result.model_dump_json()))
        self._set_state("stopped" if result.reason == "stopped" else "finished")

    def _fly_due_steps(self) -> None:
        for _ in range(self._pacer.due()):
            for message in self._simulation.advance():
                self._tell(message)
            if self._simulation.end_reason is not None:
                return
        if self._pacer.is_behind != self._is_behind:
            self._is_behind = self._pacer.is_behind
            self._send_status()

    def _tell(self, message: Message) -> None:
        """Record everything, but send no more snapshots than a screen can show."""
        if not isinstance(message, Snapshot):
            self._recorder.write(message)  # type: ignore[arg-type]
            self._server.send(("event", message.model_dump_json()))
            if isinstance(message, Event) and message.name == "waypoint_reached":
                self._send_fuel()
            return
        ended = self._simulation.end_reason is not None
        if not self._humans or message.seq % 2 == 0 or ended:
            self._recorder.write(message)
        now = time.perf_counter()
        rate = 2 * SPECTATOR_RATE if self._humans else SPECTATOR_RATE
        # At high speed there are more snapshots than needed. A little early is fine.
        if now >= self._next_snapshot or ended:
            self._next_snapshot = now + 0.9 / rate
            self._server.send(("snapshot", message.model_dump_json()))

    def _listen(self) -> None:
        """Carry out all commands that have arrived. The server has checked them already."""
        while self._simulation.end_reason is None and self._server.poll():
            command = COMMAND.validate_json(self._server.recv())
            if isinstance(command, PauseCommand):
                if self._state in ("running", "waiting_for_player"):
                    self._set_state("paused")
            elif isinstance(command, ResumeCommand):
                if self._state in ("paused", "waiting_for_player"):
                    self._pacer.restart()
                    self._set_state("running")
            elif isinstance(command, StopCommand):
                for message in self._simulation.stop():
                    self._tell(message)
            elif isinstance(command, SetSpeedCommand):
                self._speed = command.speed
                self._pacer.set_speed(command.speed)
                self._send_status()
            elif isinstance(command, ControlCommand | AssistCommand):
                self._humans[command.aircraft].receive(command)

    def _send_fuel(self) -> None:
        referee = self._simulation.referee
        jets = tuple(
            JetLegs(id=name, legs_kg=tuple(leg.fuel_kg for leg in referee.finished_legs(name)))
            for name in self._request.pilots
        )
        self._server.send(("fuel", FuelTotals(type="fuel", aircraft=jets).model_dump_json()))

    def _set_state(self, state: RunState) -> None:
        self._state = state
        self._send_status()

    def _send_status(self) -> None:
        status = RunStatus(
            type="status",
            state=self._state,
            speed=self._speed,
            slower_than_real_time=self._is_behind,
        )
        self._server.send(("status", status.model_dump_json()))

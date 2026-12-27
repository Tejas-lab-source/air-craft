"""Start, watch and stop the processes that do the work."""

import asyncio
import json
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from multiprocessing import get_context
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnProcess
from pathlib import Path
from typing import Literal

import psutil  # type: ignore[import-untyped]

from aircraft.api.errors import ApiError
from aircraft.api.mailbox import Mailbox
from aircraft.api.view_filter import player_event, player_snapshot
from aircraft.contracts.api import ComparisonRequest, RunView, Work
from aircraft.contracts.base import AircraftId, Message
from aircraft.contracts.commands import Command, PauseCommand, ResumeCommand, StopCommand
from aircraft.contracts.events import Event
from aircraft.contracts.live import FuelTotals, RunState, RunStatus
from aircraft.contracts.recording import RunResult
from aircraft.contracts.run_request import RunRequest
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot
from aircraft.rl.jobs import (
    ask_job,
    forget_wishes,
    list_jobs,
    read_job,
    write_job,
    write_process,
)
from aircraft.simulation.children import end_child, start_child
from aircraft.simulation.live import LiveJob, fly_live
from aircraft.storage.files import replace_text, work_path

ENDED: tuple[RunState, ...] = ("finished", "stopped", "failed")
RUNS_TO_REMEMBER = 20


class Watcher:
    """One connected browser: a spectator, or the player of one jet."""

    def __init__(self, player: AircraftId | None) -> None:
        self.player = player
        self.mailbox = Mailbox()

    def show_event(self, event: Event) -> None:
        shown: Message | None = event if self.player is None else player_event(event, self.player)
        if shown is not None:
            self.mailbox.put_important(shown.model_dump_json())

    def show_fuel(self, fuel: FuelTotals) -> None:
        if self.player is None:  # it tells about both jets
            self.mailbox.put_important(fuel.model_dump_json())

    def show_snapshot(self, snapshot: Snapshot) -> None:
        shown = snapshot if self.player is None else player_snapshot(snapshot, self.player)
        self.mailbox.put_snapshot(shown.model_dump_json())


class LiveRun:
    """The server's side of one run. Everything here happens in the event loop, except `_read`."""

    def __init__(self, job: LiveJob, request: RunRequest) -> None:
        self.run_id = job.run_id
        self.request = request
        self.afterburner = job.afterburner
        self.humans = {name for name, pilot in request.pilots.items() if pilot.type == "human"}
        self.status = RunStatus(
            type="status", state="starting", speed=request.speed, slower_than_real_time=False
        )
        self.result: RunResult | None = None
        self.error: str | None = None
        self._events: list[Event] = []
        self._snapshot: Snapshot | None = None
        self._fuel: FuelTotals | None = None
        self._watchers: set[Watcher] = set()
        self._paused_by_absence = False
        self._loop = asyncio.get_running_loop()
        self._pipe, far_end = get_context("spawn").Pipe()
        self.process: SpawnProcess = start_child(fly_live, job, far_end)
        far_end.close()  # only the child holds it now, so its end is noticed
        threading.Thread(target=self._read, args=(self._pipe,), daemon=True).start()

    @property
    def has_ended(self) -> bool:
        return self.status.state in ENDED

    def view(self) -> RunView:
        return RunView(
            run_id=self.run_id,
            request=self.request,
            state=self.status.state,
            speed=self.status.speed,
            slower_than_real_time=self.status.slower_than_real_time,
            sim_time_s=self._snapshot.sim_time_s if self._snapshot else 0.0,
            afterburner=self.afterburner,
            error=self.error,
            result=self.result,
        )

    def join(self, watcher: Watcher) -> None:
        """A new browser gets the present state and all events so far, then everything new."""
        for event in self._events:
            watcher.show_event(event)
        if self._fuel is not None:
            watcher.show_fuel(self._fuel)
        if self._snapshot is not None:
            watcher.show_snapshot(self._snapshot)
        watcher.mailbox.put_important(self.status.model_dump_json())
        if self.has_ended:
            watcher.mailbox.close()
            return
        self._watchers.add(watcher)
        if watcher.player is not None and self.everybody_is_here():
            waiting = self.status.state == "waiting_for_player" or self._paused_by_absence
            if waiting or self.status.state == "starting":
                self._paused_by_absence = False
                self.send(ResumeCommand(type="resume"))

    def leave(self, watcher: Watcher) -> None:
        """Without spectators a run goes on, but it waits for a missing player."""
        self._watchers.discard(watcher)
        lost = watcher.player is not None and not self.everybody_is_here()
        if lost and not self.has_ended and self.status.state != "paused":
            self._paused_by_absence = True
            self.send(PauseCommand(type="pause"))

    def send(self, command: Command) -> None:
        if not self.has_ended:
            try:
                self._pipe.send(command.model_dump_json())
            except OSError:
                pass  # the process has just ended; the reader reports it

    def everybody_is_here(self) -> bool:
        """Whether every human pilot has a browser connected."""
        return self.humans <= {watcher.player for watcher in self._watchers}

    def _read(self, pipe: Connection) -> None:
        """Runs in its own thread and always reads at once, so the run never waits for us."""
        while True:
            try:
                kind, text = pipe.recv()
            except (EOFError, OSError):
                self.process.join()
                self._in_loop(self._on_end)
                return
            message: Message | str = text
            if kind == "snapshot":
                message = Snapshot.model_validate_json(text)
            elif kind == "event":
                message = Event.model_validate_json(text)
            elif kind == "fuel":
                message = FuelTotals.model_validate_json(text)
            elif kind == "status":
                message = RunStatus.model_validate_json(text)
            elif kind == "result":
                message = RunResult.model_validate_json(text)
            self._in_loop(self._on_message, message)

    def _in_loop(self, function: Callable[..., None], *arguments: object) -> None:
        try:
            self._loop.call_soon_threadsafe(function, *arguments)
        except RuntimeError:
            pass  # the server has stopped, so nobody is interested any more

    def _on_message(self, message: Message | str) -> None:
        if isinstance(message, Snapshot):
            self._snapshot = message
            for watcher in self._watchers:
                watcher.show_snapshot(message)
        elif isinstance(message, Event):
            self._events.append(message)
            for watcher in self._watchers:
                watcher.show_event(message)
        elif isinstance(message, FuelTotals):
            self._fuel = message
            for watcher in self._watchers:
                watcher.show_fuel(message)
        elif isinstance(message, RunStatus):
            self._set_status(message)
        elif isinstance(message, RunResult):
            self.result = message
        elif isinstance(message, str):
            self.error = message

    def _on_end(self) -> None:
        """The pipe is closed, so the process is gone. If the run had not ended, it crashed."""
        if not self.has_ended:
            self.error = self.error or "The simulation process ended unexpectedly"
            self._set_status(self.status.model_copy(update={"state": "failed"}))
        for watcher in self._watchers:
            watcher.mailbox.close()
        self._watchers.clear()

    def _set_status(self, status: RunStatus) -> None:
        self.status = status
        for watcher in self._watchers:
            watcher.mailbox.put_important(status.model_dump_json())


class RunManager:
    """One live run at a time (PROJECT.md section 18.3)."""

    def __init__(self, data_folder: Path) -> None:
        self._data = data_folder
        self._runs: dict[str, LiveRun] = {}

    def start(self, request: RunRequest, scenario: Scenario, afterburner: bool) -> LiveRun:
        for run in self._runs.values():
            if not run.has_ended:
                raise ApiError(
                    409, "run_active", f"Run {run.run_id} is still going on. Stop it first"
                )
        now = datetime.now()
        run_id = f"{request.scenario_id[:40]}-{now:%Y%m%d-%H%M%S}-{now.microsecond // 1000:03}"
        job = LiveJob(
            run_id=run_id,
            scenario_json=scenario.model_dump_json(),
            request_json=request.model_dump_json(),
            afterburner=afterburner,
            data_folder=self._data,
        )
        self._runs[run_id] = LiveRun(job, request)
        while len(self._runs) > RUNS_TO_REMEMBER:
            del self._runs[next(iter(self._runs))]
        return self._runs[run_id]

    def get(self, run_id: str) -> LiveRun:
        if run_id not in self._runs:
            raise ApiError(404, "unknown_run", f"There is no run {run_id!r}")
        return self._runs[run_id]

    def shut_down(self) -> None:
        """Ask every run to end, so that its recording is complete, then make sure."""
        for run in self._runs.values():
            run.send(StopCommand(type="stop"))
        for run in self._runs.values():
            end_child(run.process, patience_s=3)


def _train(job_id: str, data_folder: Path) -> None:
    _be_polite()
    from aircraft.rl.train import Trainer  # PyTorch is loaded in this process only

    Trainer(job_id, data_folder).run()


def _evaluate(model_id: str, processes: int, data_folder: Path) -> None:
    _be_polite()
    from aircraft.evaluation.registry import evaluate

    evaluate(model_id, "3", "validation", processes, data_folder, _reporter(data_folder))


def _compare(comparison_id: str, request_json: str, processes: int, data_folder: Path) -> None:
    _be_polite()
    from aircraft.evaluation.comparison import compare

    wish = ComparisonRequest.model_validate_json(request_json)
    compare(
        comparison_id,
        wish.pilots,
        wish.stage,
        wish.reward_version,
        wish.scenarios,
        processes,
        data_folder,
        _reporter(data_folder),
    )


def _be_polite() -> None:
    """A live flight goes first when both want the processor. Workers inherit this."""
    low = psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 10
    psutil.Process().nice(low)


def _reporter(data_folder: Path) -> Callable[[int, int], None]:
    """Writes how many flights are done, where the server can read it."""
    return lambda done, total: replace_text(work_path(data_folder), json.dumps([done, total]))


class JobManager:
    """One heavy job at a time: a training, an evaluation or a comparison."""

    def __init__(self, data_folder: Path) -> None:
        self._data = data_folder
        self._process: SpawnProcess | None = None
        self._kind: Literal["training", "evaluation", "comparison"] = "training"
        self._name = ""
        self._since = 0.0
        self.errors: dict[str, str] = {}
        """Why the last evaluation or comparison with this name failed."""

    def train(self, job_id: str) -> None:
        self.check_free()
        forget_wishes(job_id, self._data)
        job = read_job(job_id, self._data)
        process = self._start("training", job_id, _train, job_id, self._data)
        # The process does this as well, but only after some seconds of loading PyTorch.
        write_process(job_id, process.pid, self._data)
        write_job(job.model_copy(update={"status": "running"}), self._data)

    def evaluate(self, model_id: str, processes: int) -> None:
        self._start("evaluation", model_id, _evaluate, model_id, processes, self._data)

    def compare(self, comparison_id: str, request: ComparisonRequest, processes: int) -> None:
        text = request.model_dump_json()
        self._start(
            "comparison", comparison_id, _compare, comparison_id, text, processes, self._data
        )

    def _start(
        self,
        kind: Literal["training", "evaluation", "comparison"],
        name: str,
        work: Callable[..., None],
        *arguments: object,
    ) -> SpawnProcess:
        self.check_free()
        self.errors.pop(name, None)
        work_path(self._data).unlink(missing_ok=True)
        self._process = start_child(work, *arguments)
        self._kind, self._name, self._since = kind, name, time.monotonic()
        return self._process

    @property
    def busy(self) -> str | None:
        """What uses the computer now, for a person to read."""
        self.look()
        return None if self._process is None else f"{self._kind} {self._name}"

    def work(self) -> Work | None:
        """How far an evaluation or comparison is. A training has its own progress file."""
        self.look()
        if self._process is None or self._kind == "training":
            return None
        try:
            done, total = json.loads(work_path(self._data).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            done, total = 0, 0  # it is still starting
        seconds = time.monotonic() - self._since
        return Work(kind=self._kind, name=self._name, done=done, total=total, seconds=seconds)

    def look(self) -> None:
        """Notice a process that has ended. Called before every answer about jobs."""
        if self._process is None or self._process.is_alive():
            return
        if self._kind == "training":
            job = read_job(self._name, self._data)
            if job.status == "running":  # it died without a word; the last checkpoint is safe
                write_job(job.model_copy(update={"status": "failed"}), self._data)
        elif self._process.exitcode != 0:
            self.errors[self._name] = f"The {self._kind} ended with an error"
        self._process = None

    def shut_down(self) -> None:
        """A training is paused, so it can be resumed later. Then make sure that it is gone."""
        self.look()
        if self._process is None:
            return
        is_training = self._kind == "training"
        if is_training:
            try:
                ask_job(self._name, "pause", self._data)
            except ValueError:
                pass  # it has just ended by itself
        end_child(self._process, patience_s=8 if is_training else 0)
        if is_training:
            job = read_job(self._name, self._data)
            if job.status == "running":
                write_job(job.model_copy(update={"status": "paused"}), self._data)
        self._process = None

    async def let_it_end(self, patience_s: float = 15) -> None:
        """Wait for a training that says "paused" or "stopped", while its process still closes.

        The page offers the next step as soon as it reads that word, so the next step must not be
        refused. Call this before every start."""
        end = time.monotonic() + patience_s
        while self.busy is not None and self._kind == "training" and time.monotonic() < end:
            if read_job(self._name, self._data).status == "running":
                return
            await asyncio.sleep(0.05)

    def check_free(self) -> None:
        """Raise an error when another heavy job is going on."""
        busy = self.busy
        if busy is not None:
            raise ApiError(409, "job_active", f"The server is busy: {busy}. Wait, or stop it first")
        for job in list_jobs(self._data):
            if job.status == "running":  # started from the command line
                raise ApiError(409, "job_active", f"Job {job.job_id} is running already")

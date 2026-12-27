"""A real server in its own process, with real runs and real connections."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped]
import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from aircraft.api.client import ask, watch_live
from aircraft.rl.jobs import list_jobs, read_job
from aircraft.storage.files import recording_path

pytestmark = pytest.mark.slow

START = "import sys; from pathlib import Path; from aircraft.api.main import *; "
START += "port = int(sys.argv[1]); "
START += "make_server(port, Path(sys.argv[2])).run([open_socket(port)])"
RULES = {"type": "rules"}
HUMAN = {"type": "human"}


def wait_until(condition: Callable[[], bool], what: str, timeout_s: float = 40) -> None:
    end = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < end, f"Waited too long for: {what}"
        time.sleep(0.05)


class Server:
    def __init__(self, data_folder: Path) -> None:
        self.data = data_folder
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        # An own group, so that the test can press "Ctrl+Break" without hitting itself.
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP
        self.process = subprocess.Popen(
            [sys.executable, "-c", START, str(self.port), str(data_folder)], creationflags=flags
        )
        wait_until(self.answers, "the server")

    def answers(self) -> bool:
        try:
            return bool(self.ask("GET", "/api/health")["status"] == "ok")
        except (ValueError, OSError):
            return False

    def ask(self, method: str, path: str, body: object = None) -> Any:  # noqa: ANN401
        return ask(self.port, method, path, body)

    def start_run(self, a: object = RULES, b: object = RULES, speed: float = 1) -> str:
        request = {"scenario_id": "preset_4", "seed": 42, "speed": speed}
        reply = self.ask("POST", "/api/runs", request | {"pilots": {"A": a, "B": b}})
        return str(reply["run_id"])

    def run(self, run_id: str) -> Any:  # noqa: ANN401
        return self.ask("GET", f"/api/runs/{run_id}")

    def wait_for_state(self, run_id: str, state: str) -> None:
        wait_until(lambda: self.run(run_id)["state"] == state, f"state {state}")

    def watch(self, run_id: str, view: str = "view=spectator") -> ClientConnection:
        return connect(f"ws://127.0.0.1:{self.port}/api/runs/{run_id}/live?{view}")

    def family(self) -> list[psutil.Process]:
        """The server and everything below it."""
        server = psutil.Process(self.process.pid)
        return [server, *server.children(recursive=True)]

    def worker(self) -> psutil.Process:
        """The process of the run or the job, which is the one with the most memory."""
        return max(self.family()[1:], key=lambda process: process.memory_info().rss)

    def stop(self) -> None:
        """As with Ctrl+C in a terminal: every process gets the signal at the same moment."""
        if sys.platform == "win32":
            os.kill(self.process.pid, signal.CTRL_BREAK_EVENT)
        else:
            for process in self.family():
                process.send_signal(signal.SIGINT)
        self.process.wait(30)


@pytest.fixture
def server(tmp_path: Path) -> Iterator[Server]:
    server = Server(tmp_path)
    family = server.family()
    yield server
    if server.process.poll() is None:
        family = server.family()
        server.process.kill()
    server.process.wait()
    psutil.wait_procs(family, timeout=10)


def assert_all_gone(family: list[psutil.Process]) -> None:
    _, alive = psutil.wait_procs(family, timeout=15)
    assert not alive


def read(connection: ClientConnection, count: int) -> list[dict[str, Any]]:
    return [json.loads(connection.recv(timeout=20)) for _ in range(count)]


def test_a_spectator_gets_live_data_and_controls_the_run(server: Server) -> None:
    run_id = server.start_run()
    with server.watch(run_id) as spectator:
        server.wait_for_state(run_id, "running")
        states = [m for m in read(spectator, 60) if m["type"] == "state"]
        assert {jet["id"] for jet in states[-1]["aircraft"]} == {"A", "B"}

        with pytest.raises(ValueError, match="409 run_active"):
            server.start_run()

        spectator.send("nonsense")
        fly = {"type": "assist", "aircraft": "A", "input_seq": 1}
        spectator.send(json.dumps(fly | {"bank_deg": 9, "climb_mps": 0, "speed_mps": 250}))
        errors = [m["error"] for m in read(spectator, 60) if "error" in m]
        assert errors == ["invalid_command", "not_allowed"]

        spectator.send('{"type": "pause"}')
        server.wait_for_state(run_id, "paused")
        stopped_at = server.run(run_id)["sim_time_s"]
        time.sleep(0.5)
        assert server.run(run_id)["sim_time_s"] == pytest.approx(stopped_at, abs=0.1)
        spectator.send('{"type": "set_speed", "speed": 4}')
        spectator.send('{"type": "resume"}')
        server.wait_for_state(run_id, "running")

    before = server.run(run_id)["sim_time_s"]  # nobody watches, but the run goes on
    time.sleep(1)
    assert server.run(run_id)["sim_time_s"] > before + 2
    with server.watch(run_id) as spectator:
        spectator.send('{"type": "stop"}')
        messages = [json.loads(text) for text in spectator]  # until the server closes
    assert messages[-1]["state"] == "stopped"
    assert any(m.get("name") == "run_ended" for m in messages)
    assert server.run(run_id)["result"]["reason"] == "stopped"

    listed = server.ask("GET", "/api/recordings")
    assert [entry["run_id"] for entry in listed] == [run_id]


def test_the_test_client_prints_live_data(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    watch_live("preset_4", 3, 1, None, server.port)
    printed = capsys.readouterr().out
    assert "A: 7000 m, heading  90.0, 250 m/s, sees nothing  |  B: 7000 m" in printed
    assert '"reason": "stopped"' in printed


def test_a_player_never_receives_an_undetected_jet(server: Server) -> None:
    run_id = server.start_run(b=HUMAN)
    server.wait_for_state(run_id, "waiting_for_player")
    with server.watch(run_id, "view=player&aircraft=B") as player:
        with server.watch(run_id) as spectator:
            truth = next(m for m in read(spectator, 10) if m["type"] == "state")
        other = next(jet for jet in truth["aircraft"] if jet["id"] == "A")
        messages = read(player, 200)
        states = [m for m in messages if m.get("type") == "player_state"]
        assert len(states) > 150
        for message in messages:
            text = json.dumps(message)
            assert '"A"' not in text
            assert str(round(other["lon"], 2)) not in text  # the jets are 190 km apart
            assert message.get("type") in ("player_state", "status")
        assert all(m["contacts"] == [] and m["own"]["id"] == "B" for m in states)

        player.send('{"type": "set_speed", "speed": 2}')
        fly = {"type": "assist", "input_seq": 1, "bank_deg": 9, "climb_mps": 0, "speed_mps": 250}
        player.send(json.dumps(fly | {"aircraft": "A"}))
        errors = [m["error"] for m in read(player, 100) if "error" in m]
        assert errors == ["not_allowed", "not_allowed"]

    server.wait_for_state(run_id, "paused")  # the player has gone
    with server.watch(run_id) as spectator:
        spectator.send('{"type": "resume"}')
        while (message := read(spectator, 1)[0]).get("error") is None:
            pass  # what every new spectator gets first
        assert message["error"] == "not_allowed"
    with server.watch(run_id, "view=player&aircraft=B"):
        server.wait_for_state(run_id, "running")  # and is back
    with server.watch(run_id, "view=player&aircraft=A") as wrong:
        with pytest.raises(ConnectionClosed):
            read(wrong, 2)
        assert wrong.close_code == 4403


def test_a_late_spectator_gets_the_fuel_of_every_leg(server: Server) -> None:
    """The first waypoint comes after about 170 s, which is 21 s at speed 8."""
    run_id = server.start_run(speed=8)

    def totals(connection: ClientConnection) -> dict[str, list[float]]:
        message = next(m for m in read(connection, 40) if m.get("type") == "fuel")
        return {jet["id"]: jet["legs_kg"] for jet in message["aircraft"]}

    with server.watch(run_id) as spectator:
        assert totals(spectator) == {"A": [], "B": []}
    wait_until(lambda: server.run(run_id)["sim_time_s"] > 172, "the first waypoints")
    with server.watch(run_id) as spectator:
        late = totals(spectator)
        spectator.send('{"type": "stop"}')
        for _ in spectator:
            pass
    result = server.run(run_id)["result"]
    for jet in result["aircraft"]:
        assert late[jet["id"]] == [leg["fuel_kg"] for leg in jet["legs"] if leg["reached"]]
        assert len(late[jet["id"]]) == 1


def test_a_slow_client_does_not_slow_the_simulation(server: Server) -> None:
    """The slow one reads nothing for 10 s, with a small buffer, so that it is really full."""
    run_id = server.start_run(speed=8)
    server.wait_for_state(run_id, "running")
    line = socket.socket()
    line.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    line.connect(("127.0.0.1", server.port))
    address = f"ws://127.0.0.1:{server.port}/api/runs/{run_id}/live"
    lazy = connect(address, sock=line, max_queue=1, compression=None, close_timeout=1)
    with lazy, server.watch(run_id) as quick:
        begin, sim_begin = time.monotonic(), server.run(run_id)["sim_time_s"]
        states = 0
        while time.monotonic() < begin + 10:
            states += json.loads(quick.recv(timeout=5)).get("type") == "state"
        now = server.run(run_id)["sim_time_s"]
        assert now - sim_begin == pytest.approx(8 * (time.monotonic() - begin), rel=0.1)
        assert states > 200  # the other browser still gets its 30 per second

        old = 0
        while (time_s := json.loads(lazy.recv(timeout=5)).get("sim_time_s", 0)) < now:
            old += time_s > 0
        assert old < 0.5 * states  # the rest was dropped, and then it is up to date at once


def test_a_crashed_run_does_not_stop_the_server(server: Server) -> None:
    run_id = server.start_run()
    server.wait_for_state(run_id, "running")
    with server.watch(run_id) as spectator:
        server.worker().kill()
        messages = [json.loads(text) for text in spectator]
    assert messages[-1]["state"] == "failed"
    assert "ended unexpectedly" in server.run(run_id)["error"]
    assert server.answers()
    recording = server.ask("GET", "/api/recordings")
    assert len(recording) <= 1  # the last moments may be missing, but nothing breaks

    second = server.start_run()  # and the next run works
    server.wait_for_state(second, "running")


def test_stopping_the_server_stops_the_run_properly(server: Server) -> None:
    run_id = server.start_run(speed=4)
    server.wait_for_state(run_id, "running")
    with server.watch(run_id) as spectator:
        read(spectator, 30)
        family = server.family()
        assert len(family) >= 2
        server.stop()
    assert_all_gone(family)
    assert recording_path(run_id, server.data).is_file()
    from aircraft.recording.reader import read_recording

    result = read_recording(run_id, server.data).result
    assert result is not None
    assert result.reason == "stopped"


@pytest.mark.parametrize("way", ["stop", "kill"])
def test_no_training_process_is_left_behind(server: Server, way: str) -> None:
    """A training has workers of its own. When the server is killed, it cannot clean up."""
    settings = {"n_envs": 2, "n_steps": 64, "batch_size": 64, "total_steps": 1_000_000}
    request = {"job_id": "endless", "stage": "1", "settings": settings}
    server.ask("POST", "/api/training-jobs", request)
    with pytest.raises(ValueError, match="409 job_active"):
        server.ask("POST", "/api/training-jobs", request | {"job_id": "second"})
    with connect(f"ws://127.0.0.1:{server.port}/api/training-jobs/endless/live") as progress:
        assert json.loads(progress.recv(timeout=60))["type"]
        family = server.family()
        assert len(family) >= 4  # server, training and two flights
        if way == "stop":
            server.stop()
        else:
            server.process.kill()
    assert_all_gone(family)
    expected = "paused" if way == "stop" else "failed"
    assert list_jobs(server.data)[0].status == expected
    assert read_job("endless", server.data).status == expected


def test_a_training_from_the_page_until_its_model_flies(server: Server) -> None:
    """Started, paused, resumed and stopped as the page does it. The model then flies in a race,
    with a second pilot as on page 2 and with a person as on page 3."""
    settings = {"n_envs": 2, "n_steps": 64, "batch_size": 64, "total_steps": 1_000_000}
    request = {"job_id": "short", "stage": "1", "reward_version": 3, "settings": settings}
    server.ask("POST", "/api/training-jobs", request)

    def job() -> dict[str, Any]:
        jobs = server.ask("GET", "/api/training-jobs")
        return dict(next(entry for entry in jobs if entry["job"]["job_id"] == "short"))

    with connect(f"ws://127.0.0.1:{server.port}/api/training-jobs/short/live") as page:
        lines = [json.loads(page.recv(timeout=60)) for _ in range(4)]
    assert [line["type"] for line in lines[:2]] == ["start", "update"]
    assert server.ask("GET", "/api/health")["busy"] == "training short"

    seen = job()["steps"]  # the page is closed now, and the training goes on
    wait_until(lambda: job()["steps"] > seen + 1000, "more steps without a page")
    assert job()["seconds_left"] > 0

    server.ask("POST", "/api/training-jobs/short/pause")
    wait_until(lambda: job()["job"]["status"] == "paused", "the pause")
    paused_at = job()["steps"]
    time.sleep(1)
    assert job()["steps"] == paused_at

    server.ask("POST", "/api/training-jobs/short/resume")
    wait_until(lambda: job()["steps"] > paused_at + 200, "steps after the pause")
    starts = [
        line["steps"]
        for line in server.ask("GET", "/api/training-jobs/short/progress")
        if line["type"] == "start"
    ]
    assert starts == [0, paused_at]  # it went on, and did not begin again

    server.ask("POST", "/api/training-jobs/short/stop")
    wait_until(lambda: job()["job"]["status"] == "stopped", "the check of the model", 240)
    model = server.ask("GET", "/api/models/short")
    assert (model["card"]["status"], model["needs_evaluation"]) == ("candidate", True)
    with pytest.raises(ValueError, match="409 needs_evaluation"):
        server.ask("POST", "/api/models/short/decide")

    learned = {"type": "model", "model_id": "short"}
    for other in (RULES, HUMAN):
        run_id = server.start_run(a=learned, b=other)
        view = "view=player&aircraft=B" if other == HUMAN else "view=spectator"
        with server.watch(run_id, view) as page:
            server.wait_for_state(run_id, "running")
            wait_until(lambda run_id=run_id: server.run(run_id)["sim_time_s"] > 1, "the flight")  # type: ignore[misc]
            page.send('{"type": "stop"}')
            for _ in page:
                pass


def test_a_comparison_scores_everybody_the_same_way(server: Server) -> None:
    pilots = ["rules", "tuned_rules"]
    wish = {"pilots": pilots, "reward_version": 3, "scenarios": 20}
    name = server.ask("POST", "/api/comparisons", wish)["name"]
    with pytest.raises(ValueError, match="409 job_active"):
        server.ask("POST", "/api/comparisons", wish)
    wait_until(lambda: (server.ask("GET", "/api/work") or {}).get("done", 0) > 0, "a flight")
    wait_until(lambda: server.ask("GET", "/api/work") is None, "the comparison", 200)
    result = server.ask("GET", f"/api/comparisons/{name}")
    assert (result["reward_version"], result["first_seed"]) == (3, 1_000_000)
    assert result["reference"] == "tuned_rules"
    rules, tuned = result["pilots"]
    assert tuned["score"] > rules["score"]  # its speed was chosen for this score
    assert len(rules["rewards"]) == len(tuned["rewards"]) == 20
    mean = result["pairs"][0]["difference"]["mean"]
    assert mean == pytest.approx(rules["score"] - tuned["score"])

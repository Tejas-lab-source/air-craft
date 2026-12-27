"""The REST addresses, without a real network."""

import asyncio
import gzip
import json
import socket
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from aircraft.api.errors import ApiError
from aircraft.api.main import HOST, create_app, make_server, open_socket
from aircraft.api.managers import JobManager
from aircraft.rl.jobs import (
    create_job,
    load_training_config,
    measured_speed,
    read_job,
    seconds_left,
    write_job,
)
from aircraft.rl.observation import OBSERVATION_SIZE
from aircraft.rl.reward import CONFIG_FOLDER, load_waypoint_reward
from aircraft.scenarios.loader import BUILT_IN_IDS, PRESET_FOLDER

BASE = "http://127.0.0.1"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path), base_url=BASE) as client:
        yield client


def preset_text() -> str:
    return (PRESET_FOLDER / "preset_1.json").read_text(encoding="utf-8")


def test_the_server_listens_only_on_this_computer(tmp_path: Path) -> None:
    server = make_server(8000, tmp_path)
    assert HOST == server.config.host == "127.0.0.1"
    assert server.config.workers == 1


def test_a_port_in_use_gives_a_clear_error() -> None:
    with open_socket(0) as first, pytest.raises(ValueError, match="running already"):
        first.listen()
        open_socket(first.getsockname()[1])


def test_small_messages_are_sent_at_once() -> None:
    """Python does this only for sockets that are named as TCP. Every connection inherits it."""
    with open_socket(0) as listener:
        assert listener.proto == socket.IPPROTO_TCP


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


@pytest.mark.parametrize("word", ["paused", "stopped"])
def test_the_next_step_waits_until_a_training_has_closed(
    word: Literal["paused", "stopped"], tmp_path: Path
) -> None:
    """The word is in the file before the process is gone. "Resume" was refused in between."""
    job = create_job("closing", "1", load_training_config(), 0, None, "", tmp_path)
    write_job(job.model_copy(update={"status": word}), tmp_path)
    jobs = JobManager(tmp_path)
    jobs._start("training", "closing", _sleep, 1.0)
    with pytest.raises(ApiError, match="busy"):
        jobs.check_free()
    asyncio.run(jobs.let_it_end())
    jobs.check_free()


def test_the_next_step_does_not_wait_for_a_training_that_goes_on(tmp_path: Path) -> None:
    job = create_job("busy", "1", load_training_config(), 0, None, "", tmp_path)
    jobs = JobManager(tmp_path)
    process = jobs._start("training", "busy", _sleep, 30.0)
    write_job(job.model_copy(update={"status": "running"}), tmp_path)
    began = time.monotonic()
    asyncio.run(jobs.let_it_end())
    assert time.monotonic() - began < 1
    process.kill()
    process.join()


def test_health(api: TestClient) -> None:
    reply = api.get("/api/health").json()
    assert reply["status"] == "ok"
    assert reply["versions"]["jsbsim"] == "1.3.3"


def test_other_websites_are_refused(api: TestClient) -> None:
    ours = api.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert ours.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert api.get("/api/health", headers={"Origin": "http://evil.example"}).status_code == 403
    assert api.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_scenarios_are_saved_read_and_deleted(api: TestClient) -> None:
    listed = api.get("/api/scenarios").json()
    assert [entry["id"] for entry in listed] == list(BUILT_IN_IDS)
    scenario = json.loads(preset_text()) | {"name": "My first race!"}
    ids = [api.post("/api/scenarios", json=scenario).json()["id"] for _ in range(2)]
    assert ids == ["my-first-race", "my-first-race-2"]
    assert api.get("/api/scenarios/my-first-race").json()["scenario"]["name"] == "My first race!"
    assert len(api.get("/api/scenarios").json()) == len(BUILT_IN_IDS) + 2
    assert api.delete("/api/scenarios/my-first-race").status_code == 204
    assert api.get("/api/scenarios/my-first-race").status_code == 404


def test_presets_cannot_be_deleted(api: TestClient) -> None:
    reply = api.delete("/api/scenarios/preset_1")
    assert (reply.status_code, reply.json()["error"]) == (403, "read_only")


def test_an_invalid_scenario_names_the_field(api: TestClient) -> None:
    scenario = json.loads(preset_text())
    scenario["aircraft"][1]["fuel_kg"] = 99999
    checked = api.post("/api/scenarios/validate", json=scenario).json()
    assert not checked["valid"]
    assert checked["errors"][0]["field"] == "aircraft[1].fuel_kg"
    saved = api.post("/api/scenarios", json=scenario)
    assert (saved.status_code, saved.json()["field"]) == (422, "aircraft[1].fuel_kg")
    assert api.post("/api/scenarios/validate", content=b"{oops").json()["valid"] is False


@pytest.mark.parametrize("path", ["scenarios", "recordings", "models", "runs"])
def test_unknown_and_dangerous_ids(api: TestClient, path: str) -> None:
    assert api.get(f"/api/{path}/nothing").status_code == 404
    assert api.get(f"/api/{path}/a.b").status_code == 422
    assert api.get(f"/api/{path}/..%2F..%2Fconfig").status_code in (404, 422)


def test_run_requests_are_checked(api: TestClient) -> None:
    def refused(**changes: object) -> dict[str, object]:
        rules = {"type": "rules"}
        request = {
            "scenario_id": "preset_4",
            "seed": 1,
            "speed": 1,
            "pilots": {"A": rules, "B": rules},
        }
        reply = api.post("/api/runs", json=request | changes)
        assert reply.status_code in (404, 422)
        return dict(reply.json())

    assert refused(scenario_id="nothing")["error"] == "unknown_scenario"
    assert refused(pilots={"A": {"type": "rules"}})["field"] == "pilots"
    model = {"A": {"type": "rules"}, "B": {"type": "model", "model_id": "nothing"}}
    assert refused(pilots=model)["field"] == "pilots.B.model_id"
    assert refused(speed=100)["error"] == "invalid_request"


def test_recordings_skip_broken_files(api: TestClient, tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    folder.mkdir()
    (folder / "broken.jsonl.gz").write_bytes(b"not a recording")
    (folder / "other.jsonl.gz").write_bytes(gzip.compress(b'{"type": "state"}\n'))
    assert api.get("/api/recordings").json() == []


def test_training_options_match_the_real_settings(api: TestClient) -> None:
    options = api.get("/api/training-options").json()
    assert [stage["id"] for stage in options["stages"]] == ["1", "2", "3"]
    assert sum(group["count"] for group in options["inputs"]) == OBSERVATION_SIZE
    assert options["standard_reward"] == 3
    defaults = load_training_config().model_dump()
    for option in options["settings"]:
        assert option["min"] <= option["default"] <= option["max"]
        assert option["default"] == defaults[option["name"]]


def test_training_requests_are_checked(api: TestClient, tmp_path: Path) -> None:
    def refused(**changes: object) -> str:
        reply = api.post("/api/training-jobs", json={"job_id": "job", "stage": "1"} | changes)
        assert reply.status_code == 422
        return str(reply.json()["field"])

    assert refused(settings={"learning_rate": 5}) == "settings.learning_rate"
    assert refused(settings={"n_envs": 1.5}) == "settings.n_envs"
    assert refused(settings={"batch_size": "NaN"}) == "settings.batch_size"
    assert refused(settings={"secret": 1}) == "settings.secret"
    assert refused(stage="99") == "stage"
    assert refused(parent_model="nothing") == "parent_model"
    assert refused(reward_version=99) == "reward_version"
    assert refused(settings={"batch_size": 8192, "n_envs": 1, "n_steps": 64}) == (
        "settings.batch_size"
    )
    assert not (tmp_path / "training").exists() or not list((tmp_path / "training").iterdir())
    assert api.post("/api/training-jobs/nothing/pause").status_code == 404


def test_a_job_whose_process_died_is_marked_failed(api: TestClient, tmp_path: Path) -> None:
    create_job("dead", "1", load_training_config(), 0, None, "", tmp_path)
    write_job(read_job("dead", tmp_path).model_copy(update={"status": "running"}), tmp_path)
    assert api.get("/api/training-jobs").json()[0]["job"]["status"] == "failed"
    assert read_job("dead", tmp_path).status == "failed"


@pytest.mark.parametrize(("first", "count"), [(1_000_000, 100), (2_000_000, 100), (999_999, 2)])
def test_a_training_can_never_use_the_scenarios_that_judge_it(
    api: TestClient, tmp_path: Path, first: int, count: int
) -> None:
    """Neither the validation seeds nor the final test seeds (PROJECT.md section 16.1)."""
    wish = {"job_id": "cheat", "stage": "3", "first_scenario": first, "scenarios": count}
    reply = api.post("/api/training-jobs", json=wish)
    assert (reply.status_code, reply.json()["field"]) == (422, "scenarios")
    assert not (tmp_path / "training" / "cheat").exists()


def test_no_address_of_the_page_takes_other_seeds(api: TestClient) -> None:
    """The final test counts only once. From the page it cannot even be asked for."""
    wish = {"pilots": ["rules", "tuned_rules"], "reward_version": 3}
    for extra in ({"seeds": [2_000_000]}, {"first_seed": 2_000_000}, {"scenarios": 1000}):
        assert api.post("/api/comparisons", json=wish | extra).status_code == 422
    description = json.dumps(api.get("/openapi.json").json()["paths"])
    assert "seed_set" not in description
    assert "final" not in description.replace("The final test cannot be started here", "")


def test_changed_reward_values_become_a_new_version(api: TestClient, tmp_path: Path) -> None:
    before = {path.name: path.read_bytes() for path in CONFIG_FOLDER.glob("reward.*")}
    wish = {"name": "less-fuel", "based_on": 3, "values": {"fuel_per_kg": -0.3}}
    made = api.post("/api/rewards", json=wish).json()
    assert (made["version"], made["based_on"], made["read_only"]) == (101, 3, False)
    assert made["values"]["fuel_per_kg"] == -0.3
    assert made["honest_fuel"] is True
    saved = load_waypoint_reward(101, tmp_path)
    assert (saved.name, saved.waypoint) == ("less-fuel", 10)

    second = api.post("/api/rewards", json=wish | {"name": "more", "values": {"waypoint": 20}})
    assert second.json()["version"] == 102
    assert load_waypoint_reward(101, tmp_path) == saved  # the first one has not changed
    assert {path.name: path.read_bytes() for path in CONFIG_FOLDER.glob("reward.*")} == before
    assert [reward["version"] for reward in api.get("/api/rewards").json()] == [1, 2, 3, 101, 102]


def test_wrong_reward_versions_name_the_field(api: TestClient) -> None:
    def refused(**changes: object) -> str:
        wish = {"name": "new", "based_on": 3, "values": {"fuel_per_kg": -0.3}}
        reply = api.post("/api/rewards", json=wish | changes)
        assert reply.status_code == 422
        return str(reply.json()["field"])

    assert refused(values={"fuel_per_kg": 1}) == "values.fuel_per_kg"  # points for wasting fuel
    assert refused(values={"magic": 1}) == "values.magic"
    assert refused(based_on=77) == "based_on"
    assert refused(name="../v3") == "name"
    assert refused(values={}) == "name"  # exactly version 3 again
    api.post("/api/rewards", json={"name": "new", "based_on": 3, "values": {"waypoint": 11}})
    assert refused() == "name"  # the name is taken


def test_comparisons_are_checked(api: TestClient) -> None:
    def refused(**changes: object) -> str:
        wish = {"pilots": ["rules", "tuned_rules"], "reward_version": 3, "scenarios": 20}
        reply = api.post("/api/comparisons", json=wish | changes)
        assert reply.status_code == 422
        return str(reply.json()["field"])

    assert refused(pilots=["rules"]) == "pilots"
    assert refused(pilots=["rules", "rules"]) == "pilots"
    assert refused(pilots=["rules", "nothing"]) == "pilots[1]"
    assert refused(reward_version=50) == "reward_version"


def test_the_time_left_comes_from_the_measured_speed(tmp_path: Path) -> None:
    job = create_job("timed", "1", load_training_config(), 0, None, "", tmp_path)
    running = job.model_copy(update={"status": "running"})
    lines = [
        {"type": "start", "steps": 0, "at": 0.0},
        {"type": "update", "steps": 100_000, "at": 100.0},
        {"type": "start", "steps": 100_000, "at": 5000.0},  # a long pause does not count
        {"type": "update", "steps": 200_000, "at": 5100.0},
    ]
    assert measured_speed(lines) is None  # one round after the start is not enough
    lines += [{"type": "validation", "steps": 200_000, "at": 5200.0}]  # but its time counts
    assert measured_speed(lines) == 500
    assert seconds_left(running, lines) == (3_000_000 - 200_000) / 500
    assert seconds_left(job, lines) is None  # it does not run

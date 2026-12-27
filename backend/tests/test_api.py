"""The REST addresses, without a real network."""

import gzip
import json
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aircraft.api.main import HOST, create_app, make_server, open_socket
from aircraft.rl.jobs import create_job, load_training_config, read_job, write_job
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
    assert options["stages"] == ["1", "2", "3"]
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
    refused(stage="99")
    assert not (tmp_path / "training").exists() or not list((tmp_path / "training").iterdir())
    assert api.post("/api/training-jobs/nothing/pause").status_code == 404


def test_a_job_whose_process_died_is_marked_failed(api: TestClient, tmp_path: Path) -> None:
    create_job("dead", "1", load_training_config(), 0, None, "", tmp_path)
    write_job(read_job("dead", tmp_path).model_copy(update={"status": "running"}), tmp_path)
    assert api.get("/api/training-jobs").json()[0]["job"]["status"] == "failed"
    assert read_job("dead", tmp_path).status == "failed"

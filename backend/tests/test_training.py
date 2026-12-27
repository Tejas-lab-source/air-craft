"""Training jobs: they run, pause, resume and stop, and the result can fly."""

import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from aircraft.contracts.training import ModelCard, TrainingConfig
from aircraft.pilots.base import Observation
from aircraft.pilots.model import ModelPilot
from aircraft.rl.curves import save_curves
from aircraft.rl.jobs import (
    ask_job,
    create_job,
    load_training_config,
    read_job,
    read_progress,
)
from aircraft.rl.network import load_network
from aircraft.rl.train import Trainer
from aircraft.sensors.suite import Tracks
from aircraft.simulation.runner import Simulation
from aircraft.storage.files import job_folder, model_folder, policy_file
from tests.races import CENTRE, head_on, rules
from tests.test_rules_pilot import AREA, GOAL
from tests.test_sensors import place

pytestmark = pytest.mark.slow  # every test here starts several processes


def small(total_steps: int) -> TrainingConfig:
    """Two processes and tiny updates: enough to test the job, far too little to learn."""
    changes = {
        "n_envs": 2,
        "n_steps": 64,
        "batch_size": 64,
        "n_epochs": 2,
        "total_steps": total_steps,
        "checkpoint_every_steps": 256,
        "validate_every_steps": 1_000_000,
    }
    return TrainingConfig.model_validate(load_training_config().model_dump() | changes)


@pytest.fixture(autouse=True)
def quick_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aircraft.rl.train.QUICK_VALIDATION", 1)
    monkeypatch.setattr("aircraft.rl.train.VALIDATION_SEEDS", range(1_000_000, 1_000_002))


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("data")


def test_job_from_start_to_model(data: Path) -> None:
    create_job("first", "1", small(512), 3, None, "test", data)
    assert Trainer("first", data).run() == "finished"
    assert read_job("first", data).status == "finished"

    updates = [line for line in read_progress("first", data) if line["type"] == "update"]
    assert [line["steps"] for line in updates] == [128, 256, 384, 512]
    for name in (
        "steps_per_second",
        "policy_loss",
        "value_loss",
        "entropy",
        "approx_kl",
        "clip_fraction",
        "explained_variance",
    ):
        assert all(np.isfinite(line[name]) for line in updates), name

    folder = model_folder("first", data)
    card = ModelCard.model_validate_json((folder / "model.json").read_text(encoding="utf-8"))
    assert (card.stage, card.status, card.steps) == ("1", "candidate", 512)
    assert (folder / "normalization.pkl").is_file()
    save_curves("Test", read_progress("first", data), 0.95, data / "curves.png")
    assert (data / "curves.png").read_bytes().startswith(b"\x89PNG")


def test_pause_and_resume(data: Path) -> None:
    create_job("paused", "1", small(100_000), 3, None, "", data)

    def ask_when_running() -> None:
        while not read_progress("paused", data):
            time.sleep(0.05)
        ask_job("paused", "pause", data)

    helper = threading.Thread(target=ask_when_running)
    helper.start()
    assert Trainer("paused", data).run() == "paused"
    helper.join()
    before = [line for line in read_progress("paused", data) if line["type"] == "update"]
    steps = before[-1]["steps"]
    assert steps < 100_000
    assert (job_folder("paused", data) / "checkpoints" / f"step_{steps:09}.zip").is_file()

    # Continue for two more updates. A line after the checkpoint must be forgotten.
    job_file = job_folder("paused", data) / "job.json"
    job = json.loads(job_file.read_text(encoding="utf-8"))
    job["config"]["total_steps"] = steps + 256
    job_file.write_text(json.dumps(job), encoding="utf-8")
    with (job_folder("paused", data) / "progress.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"type": "update", "steps": steps + 1}) + "\n{cut off")
    assert Trainer("paused", data).run() == "finished"
    after = [line["steps"] for line in read_progress("paused", data) if line["type"] == "update"]
    assert after == [line["steps"] for line in before] + [steps + 128, steps + 256]


def test_a_new_stage_starts_from_the_parent(data: Path) -> None:
    """Runs after the first test, which made the parent."""
    create_job("second", "2", small(128), 3, "first", "", data)
    trainer = Trainer("second", data)
    seen = []

    def remember(model: object, rewards: object) -> str:
        seen.append(model)
        return "stopped"

    trainer._learn = remember  # type: ignore[assignment, method-assign]
    trainer.run()
    from stable_baselines3 import PPO

    parent = PPO.load(policy_file("first", data)).policy.state_dict()
    child = seen[0].policy.state_dict()  # type: ignore[attr-defined]
    for name in ("log_std", "action_net.weight", "mlp_extractor.policy_net.0.weight"):
        assert np.array_equal(parent[name], child[name])
    assert not np.array_equal(parent["value_net.weight"], child["value_net.weight"])


def test_clear_errors(data: Path) -> None:
    with pytest.raises(ValueError, match="exists already"):
        create_job("first", "1", small(128), 0, None, "", data)
    with pytest.raises(ValueError, match="no model 'ghost'"):
        create_job("third", "2", small(128), 0, "ghost", "", data)
    with pytest.raises(ValueError, match="Unknown stage"):
        create_job("third", "9", small(128), 0, None, "", data)
    with pytest.raises(ValueError, match="not running"):
        ask_job("first", "pause", data)
    with pytest.raises(ValueError, match="no training job"):
        read_job("nobody", data)
    with pytest.raises(ValueError, match="not a valid ID"):
        read_job("../x", data)


def test_a_failing_job_says_so(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    create_job("broken", "1", small(128), 0, None, "", data)
    monkeypatch.setattr(Trainer, "_learn", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        Trainer("broken", data).run()
    assert read_job("broken", data).status == "failed"


# The model as a pilot


def test_a_model_flies_a_normal_race_and_repeats_exactly(data: Path) -> None:
    network = load_network(policy_file("first", data))

    def fly() -> list[object]:
        scenario = head_on().model_copy(update={"time_limit_s": 10.0})
        simulation = Simulation(scenario, {"A": ModelPilot(network), "B": rules()}, 1, False)
        return list(simulation.messages())

    assert fly() == fly()


def test_the_model_pilot_sees_its_own_last_action() -> None:
    seen = []

    def network(vector: np.ndarray) -> tuple[float, float, float]:
        seen.append(vector[22:25].tolist())
        return 0.5, -0.25, 0.0

    pilot = ModelPilot(network)
    observation = Observation(place(CENTRE), GOAL, Tracks(None, None), AREA)
    target = pilot.decide(observation)
    pilot.decide(observation)
    pilot.reset(0)
    pilot.decide(observation)
    assert seen == [[0, 0, 0], [0.5, -0.25, 0], [0, 0, 0]]
    assert (target.alt_m, target.heading_deg) == (7500, 82.5)

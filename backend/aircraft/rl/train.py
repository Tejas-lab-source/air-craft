"""Trains a network with PPO. A job can be paused, stopped and resumed (PROJECT.md section 15).

Everything a job knows is in its folder, data/training/<job_id>/:

    job.json          stage, settings, versions and status
    progress.jsonl    one line per update, and one per validation
    checkpoints/      the network and its reward statistics
    control.txt       "pause" or "stop", written by another terminal
"""

import json
import shutil
import time
from collections.abc import Sequence
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any

import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.logger import Logger
from stable_baselines3.common.vec_env import SubprocVecEnv, VecNormalize

from aircraft.contracts.training import JobStatus, ModelCard, TrainingConfig, TrainingJob
from aircraft.evaluation.score import check_gate, describe, fly_all
from aircraft.recording.recorder import git_commit
from aircraft.rl.action import ACTION_VERSION
from aircraft.rl.env import make_env
from aircraft.rl.episode import Summary
from aircraft.rl.observation import OBSERVATION_VERSION
from aircraft.rl.reward import load_hold_reward
from aircraft.rl.tasks import VALIDATION_SEEDS, load_stages
from aircraft.storage.files import DATA_FOLDER, job_folder, model_folder, policy_file

CONFIG_FILE = Path(__file__).parents[3] / "config" / "training.default.json"
QUICK_VALIDATION = 20  # seeds during training; the gate always uses all 100
NEVER = 10**9
LEARNER_THREADS = 2  # the network is small, so more threads do not make it faster

LOGGED = {
    "policy_loss": "train/policy_gradient_loss",
    "value_loss": "train/value_loss",
    "entropy": "train/entropy_loss",
    "approx_kl": "train/approx_kl",
    "clip_fraction": "train/clip_fraction",
    "explained_variance": "train/explained_variance",
    "action_spread": "train/std",
}


def load_training_config(path: Path = CONFIG_FILE) -> TrainingConfig:
    return TrainingConfig.model_validate_json(path.read_text(encoding="utf-8"))


class _FinishedEpisodes(BaseCallback):
    """Collects the summaries that the environments send when an episode ends."""

    def __init__(self) -> None:
        super().__init__()
        self.summaries: list[Summary] = []

    def _on_step(self) -> bool:
        self.summaries += [info["summary"] for info in self.locals["infos"] if "summary" in info]
        return True


class Trainer:
    """Runs one job until it is finished, paused or stopped."""

    def __init__(self, job_id: str, data_folder: Path = DATA_FOLDER) -> None:
        self._data = data_folder
        self._folder = job_folder(job_id, data_folder)
        self._job = read_job(job_id, data_folder)
        self._processes = self._job.config.n_envs

    def run(self) -> JobStatus:
        self._set_status("running")
        try:
            status = self._train()
        except KeyboardInterrupt:
            print("Interrupted. The last checkpoint is safe: use train resume to go on.")
            status = "paused"
        except BaseException:
            self._set_status("failed")
            raise
        self._set_status(status)
        return status

    def _train(self) -> JobStatus:
        config = self._job.config
        torch.set_num_threads(LEARNER_THREADS)
        checkpoint = self._last_checkpoint()
        # "spawn" works the same on Windows and Linux.
        environments = SubprocVecEnv(
            [partial(make_env, self._job.stage)] * config.n_envs, start_method="spawn"
        )
        try:
            model, rewards = self._load_or_create(environments, checkpoint)
            # Another start seed after a resume, so the same scenarios are not flown again.
            environments.seed(self._job.seed + model.num_timesteps)
            return self._learn(model, rewards)
        finally:
            environments.close()

    def _load_or_create(
        self, environments: SubprocVecEnv, checkpoint: Path | None
    ) -> tuple[PPO, VecNormalize]:
        config = self._job.config
        if checkpoint is not None:
            rewards = VecNormalize.load(str(checkpoint.with_suffix(".pkl")), environments)
            model = PPO.load(checkpoint, env=rewards, device=config.device)
            self._forget_progress_after(model.num_timesteps)
            print(f"Continuing from {model.num_timesteps} steps")
        else:
            rewards = VecNormalize(
                environments,
                norm_obs=False,
                norm_reward=config.normalize_reward,
                gamma=config.gamma,
            )
            model = PPO(
                "MlpPolicy",
                rewards,
                learning_rate=config.learning_rate,
                n_steps=config.n_steps,
                batch_size=config.batch_size,
                n_epochs=config.n_epochs,
                gamma=config.gamma,
                gae_lambda=config.gae_lambda,
                clip_range=config.clip_range,
                ent_coef=config.ent_coef,
                vf_coef=config.vf_coef,
                max_grad_norm=config.max_grad_norm,
                policy_kwargs={
                    "net_arch": {
                        "pi": list(config.policy_layers),
                        "vf": list(config.value_layers),
                    }
                },
                seed=self._job.seed,
                device=config.device,
            )
            if self._job.parent_model is not None:
                _copy_pilot(policy_file(self._job.parent_model, self._data), model)
        model.set_logger(Logger(None, []))  # we write our own progress file
        return model, rewards

    def _learn(self, model: PPO, rewards: VecNormalize) -> JobStatus:
        config = self._job.config
        while model.num_timesteps < config.total_steps:
            before, started = model.num_timesteps, time.perf_counter()
            episodes = _FinishedEpisodes()
            # A single step asks for exactly one round: collect n_steps, then one update.
            model.learn(1, callback=episodes, reset_num_timesteps=False, log_interval=NEVER)
            seconds = time.perf_counter() - started
            self._log_update(model, episodes.summaries, (model.num_timesteps - before) / seconds)

            wish = self._read_control()
            finished = model.num_timesteps >= config.total_steps
            due = _crossed(before, model.num_timesteps, config.checkpoint_every_steps)
            validate = _crossed(before, model.num_timesteps, config.validate_every_steps)
            if due or validate or finished or wish:
                checkpoint = self._save(model, rewards)
                if validate or finished:
                    self._validate(checkpoint, model.num_timesteps)
            if wish == "pause":
                return "paused"
            if wish == "stop":
                self._save_model("stopped")
                return "stopped"
        self._save_model("finished")
        return "finished"

    def _log_update(self, model: PPO, episodes: Sequence[Summary], speed: float) -> None:
        values = model.logger.name_to_value
        count = len(episodes)
        line: dict[str, Any] = {
            "type": "update",
            "steps": model.num_timesteps,
            "steps_per_second": round(speed),
            "episodes": count,
        }
        if count:
            line |= {
                "mean_reward": sum(e.reward for e in episodes) / count,
                "episode_length": sum(e.decisions for e in episodes) / count,
                "crash_rate": sum(e.failed for e in episodes) / count,
                "parts": {
                    name: sum(e.parts[name] for e in episodes) / count for name in episodes[0].parts
                },
            }
        line |= {name: float(values[key]) for name, key in LOGGED.items() if key in values}
        self._write_progress(line)
        reward = f"{line['mean_reward']:9.1f}" if count else "        -"
        print(
            f"{model.num_timesteps:9} steps  reward per episode {reward}  {speed:6.0f} steps/s",
            flush=True,
        )

    def _validate(self, checkpoint: Path, steps: int) -> None:
        summaries = self._fly(checkpoint, VALIDATION_SEEDS[:QUICK_VALIDATION])
        gate = check_gate(self._job.stage, summaries)
        reward = sum(summary.reward for summary in summaries) / len(summaries)
        self._write_progress(
            {
                "type": "validation",
                "steps": steps,
                "checkpoint": checkpoint.name,
                "flights": len(summaries),
                "mean_reward": reward,
                "gate_share": gate.share,
                "failed_flights": sum(summary.failed for summary in summaries),
                "mean_time_s": sum(s.time_s for s in summaries) / len(summaries),
                "mean_fuel_kg": sum(s.fuel_used_kg for s in summaries) / len(summaries),
            }
        )
        print(f"          validation: reward {reward:.1f}. {gate.text}", flush=True)

    def _save_model(self, status: JobStatus) -> None:
        """Fly the best checkpoint on all validation seeds and keep it as a model."""
        best = self._best_checkpoint()
        if best is None:
            print("No checkpoint was validated, so no model was saved.")
            return
        checkpoint, steps = best
        print(f"Best checkpoint: {checkpoint.name}. Flying all {len(VALIDATION_SEEDS)} seeds.")
        summaries = self._fly(checkpoint, VALIDATION_SEEDS)
        tuned_rules = self._fly("tuned_rules", VALIDATION_SEEDS) if self._job.stage == "3" else None
        gate = check_gate(self._job.stage, summaries, tuned_rules)
        print(describe(summaries))
        print(f"Gate of stage {self._job.stage}: {gate.text}")

        stages = load_stages()
        folder = model_folder(self._job.job_id, self._data)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(checkpoint, folder / "policy.zip")
        shutil.copy(checkpoint.with_suffix(".pkl"), folder / "normalization.pkl")
        card = ModelCard(
            version=1,
            model_id=self._job.job_id,
            task=stages.stages[self._job.stage].task,
            stage=self._job.stage,
            parent_model=self._job.parent_model,
            observation_version=OBSERVATION_VERSION,
            action_version=ACTION_VERSION,
            reward_versions={
                "waypoints": stages.waypoint_reward_version,
                "hold": load_hold_reward().version,
            },
            afterburner=stages.afterburner,
            training=self._job.model_copy(update={"status": status}),
            steps=steps,
            gate=gate.text,
            gate_passed=gate.passed,
            status="candidate",
        )
        (folder / "model.json").write_text(card.model_dump_json(indent=1), encoding="utf-8")
        print(f"Saved as model {self._job.job_id}")

    def _fly(self, policy: Path | str, seeds: Sequence[int]) -> list[Summary]:
        return fly_all(
            self._job.stage, str(policy), seeds, load_stages().afterburner, self._processes
        )

    def _save(self, model: PPO, rewards: VecNormalize) -> Path:
        path = self._folder / "checkpoints" / f"step_{model.num_timesteps:09}.zip"
        path.parent.mkdir(exist_ok=True)
        # The statistics go first: a checkpoint counts only when its .zip exists.
        rewards.save(str(path.with_suffix(".pkl")))
        unfinished = path.with_suffix(".part")
        with unfinished.open("wb") as file:
            model.save(file)
        unfinished.replace(path)
        return path

    def _last_checkpoint(self) -> Path | None:
        return max((self._folder / "checkpoints").glob("step_*.zip"), default=None)

    def _best_checkpoint(self) -> tuple[Path, int] | None:
        """Fewest failed flights first, then the highest reward, on validation seeds."""
        validations = [
            line
            for line in read_progress(self._job.job_id, self._data)
            if line["type"] == "validation"
        ]
        if not validations:
            return None
        best = max(validations, key=lambda line: (-line["failed_flights"], line["mean_reward"]))
        return self._folder / "checkpoints" / best["checkpoint"], best["steps"]

    def _read_control(self) -> str | None:
        path = self._folder / "control.txt"
        if not path.is_file():
            return None
        wish = path.read_text(encoding="utf-8").strip()
        path.unlink()
        return wish

    def _set_status(self, status: JobStatus) -> None:
        self._job = self._job.model_copy(update={"status": status})
        write_job(self._job, self._data)

    def _write_progress(self, line: dict[str, Any]) -> None:
        with (self._folder / "progress.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")

    def _forget_progress_after(self, steps: int) -> None:
        """Lines after the checkpoint describe work that was lost and will be done again."""
        lines = read_progress(self._job.job_id, self._data)
        with (self._folder / "progress.jsonl").open("w", encoding="utf-8") as file:
            file.writelines(json.dumps(line) + "\n" for line in lines if line["steps"] <= steps)


def create_job(
    job_id: str,
    stage: str,
    config: TrainingConfig,
    seed: int,
    parent_model: str | None,
    note: str,
    data_folder: Path = DATA_FOLDER,
) -> TrainingJob:
    folder = job_folder(job_id, data_folder)
    if folder.exists():
        raise ValueError(f"Job {job_id!r} exists already: use another ID, or train resume")
    if stage not in load_stages().stages:
        raise ValueError(f"Unknown stage {stage!r}")
    if parent_model is not None:
        policy_file(parent_model, data_folder)  # a clear error now, not after the start
    job = TrainingJob(
        version=1,
        job_id=job_id,
        stage=stage,
        parent_model=parent_model,
        seed=seed,
        note=note,
        config=config,
        status="paused",
        git_commit=git_commit(),
        libraries={
            name: version(name) for name in ("torch", "stable_baselines3", "gymnasium", "jsbsim")
        },
    )
    folder.mkdir(parents=True)
    write_job(job, data_folder)
    return job


def ask_job(job_id: str, wish: str, data_folder: Path = DATA_FOLDER) -> None:
    """Leave a note for the running job. It reads the note after its current update."""
    job = read_job(job_id, data_folder)
    if job.status != "running":
        raise ValueError(f"Job {job_id!r} is not running, it is {job.status}")
    (job_folder(job_id, data_folder) / "control.txt").write_text(wish, encoding="utf-8")


def read_job(job_id: str, data_folder: Path = DATA_FOLDER) -> TrainingJob:
    path = job_folder(job_id, data_folder) / "job.json"
    if not path.is_file():
        raise ValueError(f"There is no training job {job_id!r}")
    return TrainingJob.model_validate_json(path.read_text(encoding="utf-8"))


def write_job(job: TrainingJob, data_folder: Path = DATA_FOLDER) -> None:
    path = job_folder(job.job_id, data_folder) / "job.json"
    path.write_text(job.model_dump_json(indent=1), encoding="utf-8")


def read_progress(job_id: str, data_folder: Path = DATA_FOLDER) -> list[dict[str, Any]]:
    path = job_folder(job_id, data_folder) / "progress.jsonl"
    if not path.is_file():
        return []
    lines = []
    for text in path.read_text(encoding="utf-8").splitlines():
        try:
            lines.append(json.loads(text))
        except json.JSONDecodeError:
            break  # the last line was cut off by a crash
    return lines


def _copy_pilot(parent: Path, model: PPO) -> None:
    """Copy the part of the network that flies, and how much it tries out.

    The part that predicts future points starts fresh, because another task has other points.
    """
    weights = PPO.load(parent, device="cpu").policy.state_dict()
    own = model.policy.state_dict()
    for name in own:
        if "value" not in name and "vf" not in name:
            own[name] = weights[name]
    model.policy.load_state_dict(own)


def _crossed(before: int, after: int, every: int) -> bool:
    return before // every != after // every

"""The commands for training and scoring. PyTorch is only loaded when one of them needs it.

`python -m aircraft.cli train ...`, `score ...` and `hold ...` end up here.
"""

import argparse
from pathlib import Path

from aircraft.contracts.training import TrainingConfig
from aircraft.control.step_tests import draw_flights
from aircraft.evaluation.score import (
    STAGE_1_ON_TARGET,
    STAGE_2_WAYPOINTS,
    check_gate,
    describe,
    fly_all,
)
from aircraft.rl.curves import save_curves
from aircraft.rl.episode import Episode
from aircraft.rl.policies import make_policy
from aircraft.rl.reward import load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import VALIDATION_SEEDS, load_stages, make_task
from aircraft.scenarios.generator import load_generator_config
from aircraft.simulation.jsbsim_engine import AircraftState
from aircraft.storage.files import DATA_FOLDER, job_folder, policy_file


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    train = commands.add_parser("train", help="train a network, or control a training job")
    actions = train.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start", help="start a new job")
    start.add_argument("job", help="a new name, such as hold-1")
    start.add_argument("--stage", required=True, choices=("1", "2"))
    start.add_argument("--from", dest="parent", help="model to start from")
    start.add_argument("--steps", type=int, help="decisions to learn from")
    start.add_argument("--envs", type=int, help="flights at once, one process each")
    start.add_argument("--seed", type=int, default=0)
    start.add_argument("--config", type=Path, help="other settings file")
    start.add_argument("--note", default="", help="what this run tries")
    for name, text in (
        ("resume", "continue from the last checkpoint"),
        ("pause", "save and end the running job; resume continues it"),
        ("stop", "end the running job and keep its best model"),
        ("status", "show the state and the last results of a job"),
        ("curves", "draw the learning curves of a job"),
    ):
        actions.add_parser(name, help=text).add_argument("job")

    score = commands.add_parser("score", help="reward and gate on the validation seeds")
    score.add_argument("pilot", help="rules, rules_as_actions, random or model:<id>")
    score.add_argument("--stage", required=True, choices=("1", "2", "3"))
    score.add_argument("--afterburner", action="store_true", help="allow the afterburner")
    score.add_argument("--processes", type=int, default=4)

    hold = commands.add_parser("hold", help="watch a pilot do the hold task, next to the rules")
    hold.add_argument("pilot", help="rules, random or model:<id>")
    hold.add_argument("--seed", type=int, default=VALIDATION_SEEDS[0])


def run_command(args: argparse.Namespace) -> None:
    if args.command == "score":
        _score(args.pilot, args.stage, args.afterburner, args.processes)
    elif args.command == "hold":
        _hold(args.pilot, args.seed)
    elif args.action == "start":
        _start(args)
    else:
        _control(args.action, args.job)


def _start(args: argparse.Namespace) -> None:
    from aircraft.rl.train import Trainer, create_job, load_training_config

    config = load_training_config(args.config) if args.config else load_training_config()
    changes = {"total_steps": args.steps, "n_envs": args.envs}
    wanted = {name: value for name, value in changes.items() if value is not None}
    # Built anew, so that the changed values are checked as well.
    config = TrainingConfig.model_validate(config.model_dump() | wanted)
    create_job(args.job, args.stage, config, args.seed, args.parent, args.note)
    print(f"Job {args.job}: stage {args.stage}, {config.total_steps} steps, {config.n_envs} envs")
    print(f"Pause it from another terminal: python -m aircraft.cli train pause {args.job}")
    print(f"The job is {Trainer(args.job).run()}.")


def _control(action: str, job_id: str) -> None:
    from aircraft.rl.train import Trainer, ask_job, read_job, read_progress

    job = read_job(job_id)
    if action == "resume":
        if job.status == "finished":
            raise ValueError(f"Job {job_id!r} is finished already")
        print(f"The job is {Trainer(job_id).run()}.")
    elif action in ("pause", "stop"):
        ask_job(job_id, action)
        print(f"Asked {job_id} to {action}. It does so after its current update.")
    elif action == "status":
        lines = read_progress(job_id)
        print(f"{job_id}: {job.status}, stage {job.stage}, goal {job.config.total_steps} steps")
        for kind in ("update", "validation"):
            last = next((line for line in reversed(lines) if line["type"] == kind), None)
            print(f"Last {kind}: {last}")
    else:
        needed = STAGE_1_ON_TARGET if job.stage == "1" else STAGE_2_WAYPOINTS
        path = job_folder(job_id) / "curves.png"
        save_curves(f"Training {job_id} (stage {job.stage})", read_progress(job_id), needed, path)
        print(f"Curves saved as {path}")


def _score(pilot: str, stage: str, afterburner: bool, processes: int) -> None:
    summaries = fly_all(stage, _policy_name(pilot), VALIDATION_SEEDS, afterburner, processes)
    print(
        f"{pilot}, stage {stage}, afterburner {'allowed' if afterburner else 'off'}, seeds "
        f"{VALIDATION_SEEDS[0]} to {VALIDATION_SEEDS[-1]}"
    )
    print(describe(summaries))
    if stage in ("1", "2"):
        print(f"Gate of stage {stage}: {check_gate(stage, summaries).text}")


def _hold(pilot: str, seed: int) -> None:
    """Fly one hold task with this pilot and with the rules pilot, and draw both."""
    runs = {pilot: _hold_flight(_policy_name(pilot), seed)}
    if pilot != "rules":
        runs["rules"] = _hold_flight("rules", seed)
    config = load_stages()
    target = make_task(config.stages["1"], seed, load_generator_config(), config.hold).hold
    if target is None:
        raise ValueError("Stage 1 must be a hold task")
    print(
        f"Target: {target.alt_m:.0f} m, heading {target.heading_deg:.1f}, "
        f"{target.speed_mps:.1f} m/s"
    )
    print("pilot                time_s   alt_m  heading_deg  speed_mps")
    for name, states in runs.items():
        for state in (states[0], states[300], states[600], states[-1]):
            print(
                f"{name:20} {state.sim_time_s:6.1f} {state.alt_m:7.1f} "
                f"{state.heading_deg:12.1f} {state.speed_mps:10.1f}"
            )
    path = DATA_FOLDER / "hold" / f"{pilot.replace(':', '_')}_{seed}.png"
    draw_flights(f"Hold task, seed {seed}", target, runs, path)
    print(f"Plot saved as {path}")


def _hold_flight(policy: str, seed: int) -> list[AircraftState]:
    config = load_stages()
    task = make_task(config.stages["1"], seed, load_generator_config(), config.hold)
    episode = Episode(task, seed, config.afterburner, load_waypoint_reward(), load_hold_reward())
    choose = make_policy(policy, seed)
    states = [episode.state]
    while episode.end_reason is None:
        episode.fly(*choose(episode.observe()))
        states.append(episode.state)
    return states


def _policy_name(pilot: str) -> str:
    """ "model:hold-1" becomes the path of that model's network."""
    kind, _, model_id = pilot.partition(":")
    if kind == "model":
        return str(policy_file(model_id))
    if pilot not in ("rules", "rules_as_actions", "random"):
        raise ValueError(f"Unknown pilot {pilot!r}: use rules, random or model:<id>")
    return pilot

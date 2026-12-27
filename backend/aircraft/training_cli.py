"""The commands for training and scoring. PyTorch is only loaded when one of them needs it.

`python -m aircraft.cli train ...`, `score ...` and `hold ...` end up here.
"""

import argparse
import math
import statistics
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
from aircraft.rl.jobs import (
    ask_job,
    create_job,
    load_training_config,
    read_job,
    read_progress,
)
from aircraft.rl.policies import make_policy
from aircraft.rl.reward import load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import TRAINING_SEEDS, VALIDATION_SEEDS, load_stages, make_task
from aircraft.scenarios.generator import load_generator_config
from aircraft.simulation.jsbsim_engine import AircraftState
from aircraft.storage.files import DATA_FOLDER, job_folder, policy_file


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    train = commands.add_parser("train", help="train a network, or control a training job")
    actions = train.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start", help="start a new job")
    start.add_argument("job", help="a new name, such as hold-1")
    start.add_argument("--stage", required=True, choices=("1", "2", "3"))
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
    score.add_argument("pilot", help="rules, tuned_rules, rules_as_actions, random or model:<id>")
    score.add_argument("--stage", required=True, choices=("1", "2", "3"))
    score.add_argument("--afterburner", action="store_true", help="allow the afterburner")
    score.add_argument("--processes", type=int, default=4)

    hold = commands.add_parser("hold", help="watch a pilot do the hold task, next to the rules")
    hold.add_argument("pilot", help="rules, random or model:<id>")
    hold.add_argument("--seed", type=int, default=VALIDATION_SEEDS[0])

    tune = commands.add_parser("tune-rules", help="find the best speed of the rules pilot")
    tune.add_argument("speeds", type=float, nargs="+", help="speeds to try, in m/s")
    tune.add_argument("--processes", type=int, default=4)

    models = commands.add_parser("models", help="list, inspect, evaluate and compare models")
    orders = models.add_subparsers(dest="action", required=True)
    orders.add_parser("list", help="all models with their status and score")
    orders.add_parser("show", help="everything about one model").add_argument("model")
    judge = orders.add_parser("evaluate", help="fly a model against the baselines on 100 seeds")
    judge.add_argument("model")
    judge.add_argument("--stage", default="3", choices=("2", "3"))
    judge.add_argument("--processes", type=int, default=4)
    judge.add_argument(
        "--final-test", action="store_true", help="use the final test seeds: once, if accepted"
    )
    settle = orders.add_parser("decide", help="accept or reject an evaluated model")
    settle.add_argument("model")
    settle.add_argument("--stage", default="3", choices=("2", "3"))
    compare = orders.add_parser("compare", help="write a report that compares pilots")
    compare.add_argument("pilots", nargs="+", help="model IDs, rules, tuned_rules or rules@<speed>")
    compare.add_argument("--stage", default="3", choices=("2", "3"))
    compare.add_argument("--processes", type=int, default=4)
    compare.add_argument("--name", required=True, help="name of the report")


def run_command(args: argparse.Namespace) -> None:
    if args.command == "models":
        _models(args)
    elif args.command == "tune-rules":
        _tune_rules(args.speeds, args.processes)
    elif args.command == "score":
        _score(args.pilot, args.stage, args.afterburner, args.processes)
    elif args.command == "hold":
        _hold(args.pilot, args.seed)
    elif args.action == "start":
        _start(args)
    else:
        _control(args.action, args.job)


def _start(args: argparse.Namespace) -> None:
    from aircraft.rl.train import Trainer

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
    from aircraft.rl.train import Trainer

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
    if stage != "3":  # the gate of stage 3 needs the tuned rules pilot: see models evaluate
        print(f"Gate of stage {stage}: {check_gate(stage, summaries).text}")


def _models(args: argparse.Namespace) -> None:
    from aircraft.evaluation import registry
    from aircraft.evaluation.report import write_report
    from aircraft.storage.files import report_folder

    if args.action == "list":
        print("model                 stage  parent                status      stage 3 score  gate")
        for card in registry.list_cards():
            found = [e for e in card.evaluations if (e.seeds, e.stage) == ("validation", "3")]
            score = f"{found[0].score:.2f}" if found else "-"
            print(
                f"{card.model_id:20}  {card.stage:5}  {card.parent_model or '-':20}  "
                f"{card.status:10}  {score:>13}  {'passed' if card.gate_passed else 'not passed'}"
            )
    elif args.action == "show":
        print(registry.read_card(args.model).model_dump_json(indent=1))
    elif args.action == "evaluate":
        seeds: registry.SeedSet = "final_test" if args.final_test else "validation"
        result = registry.evaluate(args.model, args.stage, seeds, args.processes)
        print(f"{args.model}: {result.score:.2f}. Baselines: {result.baseline_scores}")
        print(f"Gate of stage {args.stage}: {result.gate}")
        print("\n".join(registry.describe_decisions(result.decisions)))
        print(f"Report saved in {report_folder(result.report)}")
    elif args.action == "decide":
        print(f"{args.model} is now {registry.settle(args.model, args.stage).status}")
    else:
        results, policies = registry.fly_pilots(
            args.pilots, args.stage, VALIDATION_SEEDS, args.processes
        )
        version = load_stages().waypoint_reward_version
        title = " against ".join((args.pilots[0], ", ".join(args.pilots[1:])))
        folder = report_folder(args.name)
        path = write_report(folder, title, args.stage, version, results, (), policies)
        print(f"Report saved as {path}")


def _tune_rules(speeds: list[float], processes: int) -> None:
    """On training seeds, so that the validation seeds stay fresh for the comparison."""
    seeds = TRAINING_SEEDS[:100]
    print(f"Stage 3, training seeds {seeds[0]} to {seeds[-1]}, afterburner off")
    print("speed_mps  reward  time_s  fuel_kg  failed")
    best = (-math.inf, 0.0)
    for speed in speeds:
        flights = fly_all("3", f"rules@{speed:g}", seeds, load_stages().afterburner, processes)
        reward, time_s, fuel = (
            statistics.mean(values)
            for values in zip(*((f.reward, f.time_s, f.fuel_used_kg) for f in flights), strict=True)
        )
        failed = sum(flight.failed for flight in flights)
        print(f"{speed:9g} {reward:7.2f} {time_s:7.1f} {fuel:8.1f} {failed:7}", flush=True)
        best = max(best, (reward, speed))
    print(f"Best: {best[1]:g} m/s. The tuned pilot is set in config/rules_pilot.tuned.v1.json")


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
    episode = Episode(
        task,
        seed,
        config.afterburner,
        load_waypoint_reward(config.waypoint_reward_version),
        load_hold_reward(),
    )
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
    if pilot not in ("rules", "tuned_rules", "rules_as_actions", "random"):
        raise ValueError(f"Unknown pilot {pilot!r}: use rules, random or model:<id>")
    return pilot

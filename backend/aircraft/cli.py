"""Command line entry point. Run from the backend folder: python -m aircraft.cli --help"""

import argparse
import math
import sys
import time
from collections.abc import Iterator
from pathlib import Path

from aircraft import training_cli
from aircraft.contracts.base import AircraftId
from aircraft.contracts.evaluation import BaselineReport
from aircraft.contracts.events import Event
from aircraft.contracts.recording import RunResult
from aircraft.contracts.run_request import ModelPilotChoice, PilotChoice, RulesPilotChoice
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import Snapshot
from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.control.step_tests import STEP_TESTS, run_step_test, save_plot
from aircraft.evaluation.evaluate import VALIDATION_SEEDS, fly_baseline, summary
from aircraft.pilots.base import Pilot
from aircraft.pilots.model import ModelPilot
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.recording.plot import save_map
from aircraft.recording.reader import read_recording
from aircraft.recording.recorder import Recorder, git_commit, make_header
from aircraft.scenarios.loader import BUILT_IN_IDS, ScenarioError, load_preset, load_scenario
from aircraft.scenarios.validator import Problem
from aircraft.sensors.carrier import carrier_linked, carrier_sees
from aircraft.sensors.errors import Track, load_sensor_config
from aircraft.sensors.suite import Sensors
from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.jsbsim_engine import (
    DEFAULT_DT_S,
    AircraftEngine,
    AircraftState,
    EngineError,
    StartState,
)
from aircraft.simulation.runner import Simulation
from aircraft.simulation.world import World
from aircraft.storage.files import policy_file, recording_map_path, step_test_plot, write_baseline

PRINT_EVERY_S = 10
SOURCE_NAMES = {"own": "own", "carrier": "ship"}  # the JSON says "carrier"


def fly(
    start: StartState, fuel_kg: float, target: Target, afterburner: bool, seconds: float
) -> None:
    """Fly one F-16 from a level start to a target, printing its state as it goes."""
    engine = AircraftEngine("f16", start, fuel_kg)
    controller = FlightController(load_config(), engine.trim_throttle, afterburner)
    first = engine.state

    print(
        f"F-16 from {start.alt_m:.0f} m, heading {start.heading_deg:.0f}, "
        f"{start.speed_mps:.0f} m/s with {fuel_kg:.0f} kg of fuel"
    )
    print(
        f"Target    {target.alt_m:.0f} m, heading {target.heading_deg:.0f}, "
        f"{target.speed_mps:.0f} m/s, afterburner {'allowed' if afterburner else 'off'}"
    )
    print()
    print("time_s   alt_m  heading_deg  speed_mps  bank_deg  throttle     g  fuel_kg  flow_kgps")
    _print_row(first)

    steps = max(1, round(seconds / DEFAULT_DT_S))
    steps_per_row = round(PRINT_EVERY_S / DEFAULT_DT_S)
    limits: set[str] = set()
    wall_start = time.perf_counter()
    for step in range(1, steps + 1):
        output = controller.step(target, engine.state)
        limits.update(output.limits)
        state = engine.step(output.controls)
        if step % steps_per_row == 0 or step == steps:
            _print_row(state)
    wall_time = time.perf_counter() - wall_start

    last = engine.state
    distance = distance_m(LatLon(first.lat, first.lon), LatLon(last.lat, last.lon))
    print()
    print(f"Distance from start  {distance / 1000:.2f} km")
    print(f"Fuel used            {first.fuel_kg - last.fuel_kg:.2f} kg")
    print(f"Limits applied       {', '.join(sorted(limits)) or 'none'}")
    print(f"Simulation speed     {last.sim_time_s / wall_time:.0f} x real time")


def step_tests(folder: Path | None) -> None:
    """Fly every step test with and without afterburner, print the results and save the plots."""
    config = load_config()
    print("Settling times in seconds: height within 20 m, heading 1 degree, speed 2 m/s")
    print()
    print(
        "test         afterburner  height  heading  speed  height_err_m  max_g  max_aoa  "
        "sideslip  fuel_kg"
    )
    for test in STEP_TESTS:
        results = [run_step_test(test, config, afterburner) for afterburner in (True, False)]
        for name, result in zip(("allowed", "off"), results, strict=True):
            print(
                f"{test.name:12} {name:11} {_seconds(result.alt_settle_s):>7} "
                f"{_seconds(result.heading_settle_s):>8} {_seconds(result.speed_settle_s):>6} "
                f"{result.alt_overshoot_m:13.1f} {result.max_g:6.1f} {result.max_aoa_deg:8.1f} "
                f"{result.max_sideslip_deg:9.1f} {result.fuel_used_kg:8.1f}"
            )
        # Somebody who names a folder on the command line decides where the plots go.
        path = step_test_plot(test.name) if folder is None else folder / f"{test.name}.png"
        save_plot(results[0], results[1], path)
    print()
    print(
        "height_err_m: distance past the target, or the largest error if height should not change"
    )
    print(f"Plots saved in {path.parent.resolve()}")


def validate_file(path: Path) -> int:
    """Check one scenario file and list every problem in it."""
    try:
        loaded = load_scenario(path)
    except ScenarioError as error:
        print(f"{path.name}: NOT VALID")
        _print_problems("Error", error.errors)
        return 1
    print(f"{path.name}: valid ({loaded.scenario.name})")
    _print_problems("Warning", loaded.warnings)
    return 0


def _print_problems(kind: str, problems: tuple[Problem, ...]) -> None:
    for problem in problems:
        print(f"  {kind}: {problem.field}: {problem.message}")


def _hold_course(world: World, scenario: Scenario, seconds: float) -> Iterator[None]:
    """Fly every jet at its start height, heading and speed. Pauses after every time step."""
    config = load_config()
    controllers = {
        aircraft_id: FlightController(config, throttle)
        for aircraft_id, throttle in world.trim_throttles.items()
    }
    targets = {
        aircraft.id: Target(
            aircraft.start.alt_m, aircraft.start.heading_deg, aircraft.start.speed_mps
        )
        for aircraft in scenario.aircraft
    }
    for _ in range(max(1, round(seconds / DEFAULT_DT_S))):
        states = world.states
        world.step(
            {
                aircraft_id: controller.step(targets[aircraft_id], states[aircraft_id]).controls
                for aircraft_id, controller in controllers.items()
            }
        )
        yield


def make_pilot(name: str) -> tuple[Pilot, PilotChoice]:
    """The pilot itself, and how the recording names it: "rules" or "model:<id>"."""
    if name == "rules":
        return RulesPilot(load_rules_config()), RulesPilotChoice(type="rules")
    kind, _, model_id = name.partition(":")
    if kind != "model":
        raise ValueError(f"Unknown pilot {name!r}: use rules or model:<id>")
    path = policy_file(model_id)
    from aircraft.rl.network import load_network  # loads PyTorch, which takes a few seconds

    return ModelPilot(load_network(path)), ModelPilotChoice(type="model", model_id=model_id)


def run_race(
    preset_id: str, names: dict[AircraftId, str], seed: int, afterburner: bool, run_id: str | None
) -> None:
    """Fly a preset to its end, record it and print the result."""
    if run_id is None:
        pair = f"{names['A']}_{names['B']}".replace("model:", "")
        run_id = f"{preset_id}_{pair}_{seed}{'' if afterburner else '_dry'}"
    loaded = load_preset(preset_id)
    _print_problems("Warning", loaded.warnings)
    pilots, choices = {}, {}
    for aircraft_id, name in names.items():
        pilots[aircraft_id], choices[aircraft_id] = make_pilot(name)

    simulation = Simulation(loaded.scenario, pilots, seed, afterburner)
    header = make_header(run_id, loaded.scenario, choices, seed, afterburner)
    events = []
    wall_start = time.perf_counter()
    with Recorder(header) as recorder:
        for message in simulation.messages():
            recorder.write(message)
            if isinstance(message, Event):
                events.append(message)
        recorder.finish(simulation.result)
    wall_time = time.perf_counter() - wall_start

    print(f"{loaded.scenario.name}, seed {seed}, afterburner {'allowed' if afterburner else 'off'}")
    print()
    _print_events(events)
    print()
    _print_result(simulation.result)
    print()
    print(f"Simulation speed {simulation.result.sim_time_s / wall_time:.0f} x real time")
    print(f"Recorded as {run_id}. To see it again: python -m aircraft.cli replay {run_id}")


def replay(run_id: str, every_s: float) -> None:
    """Print a recording as a table and save a map of it."""
    recording = read_recording(run_id)
    header = recording.header
    snapshots = [message for message in recording.messages if isinstance(message, Snapshot)]
    pilots = ", ".join(f"{name} {pilot.type}" for name, pilot in header.pilots.items())
    print(f"{header.scenario.name}, seed {header.seed}, pilots: {pilots}")
    print()
    print("time_s  jet      lat      lon   alt_m  heading_deg  speed_mps  fuel_kg  next  contacts")
    next_row_s = 0.0
    for snapshot in snapshots:
        if snapshot.sim_time_s < next_row_s and snapshot is not snapshots[-1]:
            continue
        next_row_s += every_s
        for jet in snapshot.aircraft:
            contacts = "+".join(contact.source for contact in jet.contacts) or "-"
            print(
                f"{snapshot.sim_time_s:6.1f}  {jet.id:3} {jet.lat:8.4f} {jet.lon:8.4f} "
                f"{jet.alt_m:7.1f} {jet.heading_deg:12.1f} {jet.speed_mps:10.1f} "
                f"{jet.fuel_kg:8.1f} {jet.waypoint:5}  {contacts}"
            )
    print()
    _print_events([message for message in recording.messages if isinstance(message, Event)])
    print()
    if recording.result is None:
        print("This recording was cut off, so there is no result.")
    else:
        _print_result(recording.result)
    path = recording_map_path(run_id)
    save_map(recording, path)
    print(f"Map saved as {path}")


def baseline(count: int, processes: int, calm_air: bool) -> None:
    """Fly the rules pilot on the validation seeds, with and without afterburner."""
    seeds = VALIDATION_SEEDS[:count]
    results = []
    for result in fly_baseline(seeds, processes, calm_air):
        results.append(result)
        if len(results) % 20 == 0:
            print(f"{len(results)} of {2 * len(seeds)} flights done", flush=True)
    report = BaselineReport(
        version=1,
        pilot="rules",
        calm_air=calm_air,
        git_commit=git_commit(),
        results=tuple(results),
    )
    print()
    print(f"Rules pilot, seeds {seeds[0]} to {seeds[-1]}{', calm air' if calm_air else ''}")
    print(summary(results))
    print(f"Saved in {write_baseline(report.model_dump_json(indent=1))}")


def _print_events(events: list[Event]) -> None:
    print("Events")
    for event in events:
        who = event.aircraft or ""
        what = event.name if event.waypoint is None else f"{event.name} {event.waypoint}"
        print(f"{event.sim_time_s:7.1f} s  {who:2} {what}")


def _print_result(result: RunResult) -> None:
    print(f"End: {result.reason} at {result.sim_time_s:.1f} s. Winner: {result.winner or 'nobody'}")
    if result.closest_distance_m is not None:
        print(f"Closest distance between the jets: {result.closest_distance_m / 1000:.1f} km")
    print("jet  waypoints  time_s  fuel_kg  own_contact_s  ship_contact_s  fuel per leg (kg)")
    for jet in result.aircraft:
        legs = "  ".join(f"{leg.fuel_kg:.1f}" + ("" if leg.reached else "*") for leg in jet.legs)
        print(
            f"{jet.id:3} {jet.waypoints_reached:6} / {jet.waypoints_total} {jet.time_s:7.1f} "
            f"{jet.fuel_used_kg:8.1f} {jet.own_contact_s:14.1f} {jet.carrier_contact_s:15.1f}  "
            f"{legs}"
        )
    if any(not leg.reached for jet in result.aircraft for leg in jet.legs):
        print("* this waypoint was not reached")


def sense_preset(preset_id: str, seconds: float, seed: int, every_s: float) -> None:
    """Fly a preset with every jet holding course, and print what each one detects."""
    scenario = load_preset(preset_id).scenario
    world = World(scenario)
    sensors = Sensors(scenario, seed, load_sensor_config())
    names = [(jet.id, source) for jet in scenario.aircraft for source in ("own", "carrier")]
    had_contact = dict.fromkeys(names, False)
    changes: list[str] = []
    row_steps = max(1, round(every_s / DEFAULT_DT_S))

    carrier_state: dict[str, str] = {}

    def watch_carriers() -> None:
        """Note when a limit of a ship is crossed, because it explains the contacts."""
        states = world.states
        for carrier in world.carriers:
            for jet in scenario.aircraft:
                if jet.id == carrier.supports:
                    inside, limit = carrier_linked(carrier, states[jet.id]), "data-link range"
                else:
                    inside, limit = carrier_sees(carrier, states[jet.id]), "coverage"
                key = f"{carrier.id}: {jet.id}"
                now = f"{'inside' if inside else 'outside'} {limit}"
                if carrier_state.get(key) != now:
                    carrier_state[key] = now
                    changes.append(f"{world.sim_time_s:7.1f} s  {key} is {now}")

    def look() -> None:
        if world.steps % 12 == 0:
            watch_carriers()
        sensors.update(world.steps, world.states)
        cells = []
        for jet in scenario.aircraft:
            state, tracks = world.states[jet.id], sensors.tracks(jet.id)
            for source, track in (("own", tracks.own), ("carrier", tracks.carrier)):
                cells.append(_describe(state, track))
                if (track is not None) != had_contact[jet.id, source]:
                    had_contact[jet.id, source] = track is not None
                    change = "lost" if track is None else "found"
                    name = f"{jet.id} {SOURCE_NAMES[source]}"
                    changes.append(f"{world.sim_time_s:7.1f} s  {name}: contact {change}")
        if world.steps % row_steps == 0:
            print(f"{world.sim_time_s:6.0f}  " + "  ".join(f"{cell:22}" for cell in cells).rstrip())

    print(f"{scenario.name}, seed {seed}")
    print("Each cell: distance to the contact, age of the report, closing speed")
    print()
    print(
        "time_s  "
        + "  ".join(f"{f'{jet} {SOURCE_NAMES[source]}':22}" for jet, source in names).rstrip()
    )
    look()
    for _ in _hold_course(world, scenario, seconds):
        look()
    print()
    print("Changes")
    for line in changes:
        print(line)
    if not any(had_contact.values()) and not any("contact" in line for line in changes):
        print("  No jet detected the other")


def _describe(own: AircraftState, track: Track | None) -> str:
    if track is None:
        return "-"
    contact = track.contact
    distance = distance_m(LatLon(own.lat, own.lon), LatLon(contact.lat, contact.lon))
    return f"{distance / 1000:.1f} km {contact.age_s:.1f} s {track.closing_speed_mps:+.0f} m/s"


def _seconds(value: float | None) -> str:
    return "never" if value is None else f"{value:.1f}"


def _print_row(state: AircraftState) -> None:
    print(
        f"{state.sim_time_s:6.1f} {state.alt_m:7.1f} {state.heading_deg:12.1f} "
        f"{state.speed_mps:10.1f} {state.roll_deg:z9.1f} {state.throttle:9.2f} {state.g:5.2f} "
        f"{state.fuel_kg:8.1f} {state.fuel_flow_kgps:10.3f}"
    )


def _positive(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError(f"must be more than 0, got {text}")
    return value


def _count(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {text}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aircraft.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    fly_parser = commands.add_parser("fly", help="fly one F-16 to a target")
    fly_parser.add_argument("--seconds", type=_positive, default=60, help="simulated time")
    fly_parser.add_argument("--alt-m", type=_positive, default=7000, help="start height")
    fly_parser.add_argument("--heading-deg", type=float, default=90, help="start heading")
    fly_parser.add_argument("--speed-mps", type=_positive, default=250, help="start speed")
    fly_parser.add_argument("--fuel-kg", type=_positive, default=3000, help="start fuel")
    fly_parser.add_argument("--to-alt-m", type=float, help="target height (default: the start)")
    fly_parser.add_argument("--to-heading-deg", type=float, help="target heading")
    fly_parser.add_argument("--to-speed-mps", type=float, help="target speed")
    fly_parser.add_argument("--no-afterburner", action="store_true", help="never use afterburner")
    step_parser = commands.add_parser("step-tests", help="test the controller and save plots")
    step_parser.add_argument("--out", type=Path, help="another folder for the plots")
    validate_parser = commands.add_parser("validate", help="check a scenario file")
    validate_parser.add_argument("file", type=Path)
    run_parser = commands.add_parser("run", help="fly a preset as a race and record it")
    run_parser.add_argument("preset", choices=BUILT_IN_IDS)
    run_parser.add_argument("--a", default="rules", help="pilot of jet A: rules or model:<id>")
    run_parser.add_argument("--b", default="rules", help="pilot of jet B")
    run_parser.add_argument("--seed", type=_count, default=42, help="for the sensor errors")
    run_parser.add_argument("--no-afterburner", action="store_true", help="never use afterburner")
    run_parser.add_argument("--id", help="name of the recording (default: made from the options)")
    replay_parser = commands.add_parser("replay", help="show a recording and save a map of it")
    replay_parser.add_argument("run_id")
    replay_parser.add_argument("--every", type=_positive, default=60, help="seconds between rows")
    baseline_parser = commands.add_parser("baseline", help="fly the rules pilot on many courses")
    baseline_parser.add_argument(
        "--count",
        type=int,
        choices=range(1, 101),
        default=100,
        metavar="1-100",
        help="how many of the 100 validation seeds",
    )
    baseline_parser.add_argument("--processes", type=int, default=4, help="flights at once")
    sense_parser = commands.add_parser("sense", help="fly a preset and print what each jet detects")
    sense_parser.add_argument("preset", choices=BUILT_IN_IDS)
    sense_parser.add_argument("--seconds", type=_positive, default=630, help="simulated time")
    sense_parser.add_argument("--every", type=_positive, default=30, help="seconds between rows")
    sense_parser.add_argument("--seed", type=_count, default=42, help="for the sensor errors")
    baseline_parser.add_argument("--calm", action="store_true", help="switch the wind off")
    training_cli.add_commands(commands)
    serve_parser = commands.add_parser("serve", help="start the API server on this computer")
    serve_parser.add_argument("--port", type=int, default=8000)
    start_parser = commands.add_parser("start", help="start the server and the web page together")
    start_parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    commands.add_parser("export-schema", help="write the message schemas for the web page")
    live_parser = commands.add_parser("live", help="test client: start a run and print live data")
    live_parser.add_argument("preset", choices=BUILT_IN_IDS)
    live_parser.add_argument("--seconds", type=_positive, default=20, help="how long to watch")
    live_parser.add_argument("--speed", type=float, default=1.0, help="0.5 to 8")
    live_parser.add_argument("--play", choices=("A", "B"), help="fly this jet and see its view")
    live_parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        if args.command == "validate":
            return validate_file(args.file)
        if args.command == "run":
            names: dict[AircraftId, str] = {"A": args.a, "B": args.b}
            run_race(args.preset, names, args.seed, not args.no_afterburner, args.id)
            return 0
        if args.command == "replay":
            replay(args.run_id, args.every)
            return 0
        if args.command == "baseline":
            baseline(args.count, args.processes, args.calm)
            return 0
        if args.command in ("train", "score", "hold", "models", "tune-rules"):
            training_cli.run_command(args)
            return 0
        if args.command == "serve":
            from aircraft.api.main import serve  # the web libraries are only needed here

            serve(args.port)
            return 0
        if args.command == "start":
            from aircraft.api.start import start_all

            start_all(open_browser=not args.no_browser)
            return 0
        if args.command == "export-schema":
            from aircraft.api.schema import SCHEMA_FILE, write_schema

            write_schema()
            print(f"Saved {SCHEMA_FILE}. Next: npm run types, in the frontend folder")
            return 0
        if args.command == "live":
            from aircraft.api.client import watch_live

            watch_live(args.preset, args.seconds, args.speed, args.play, args.port)
            return 0
        if args.command == "sense":
            sense_preset(args.preset, args.seconds, args.seed, args.every)
            return 0
        if args.command == "step-tests":
            step_tests(args.out)
            return 0
        start = StartState(14.6, 87.2, args.alt_m, args.heading_deg, args.speed_mps)
        target = Target(
            alt_m=start.alt_m if args.to_alt_m is None else args.to_alt_m,
            heading_deg=start.heading_deg if args.to_heading_deg is None else args.to_heading_deg,
            speed_mps=start.speed_mps if args.to_speed_mps is None else args.to_speed_mps,
        )
        fly(start, args.fuel_kg, target, not args.no_afterburner, args.seconds)
    except (EngineError, OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

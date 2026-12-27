"""Command line entry point. Run from the backend folder: python -m aircraft.cli --help"""

import argparse
import math
import sys
import time
from pathlib import Path

from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.control.step_tests import STEP_TESTS, run_step_test, save_plot
from aircraft.scenarios.loader import PRESET_IDS, ScenarioError, load_preset, load_scenario
from aircraft.scenarios.validator import Problem
from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.jsbsim_engine import (
    DEFAULT_DT_S,
    AircraftEngine,
    AircraftState,
    EngineError,
    StartState,
)
from aircraft.simulation.world import World

PRINT_EVERY_S = 10
PLOT_FOLDER = Path(__file__).parents[2] / "data" / "step_tests"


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


def step_tests(folder: Path) -> None:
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
        save_plot(results[0], results[1], folder)
    print()
    print(
        "height_err_m: distance past the target, or the largest error if height should not change"
    )
    print(f"Plots saved in {folder.resolve()}")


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


def run_preset(preset_id: str, seconds: float) -> None:
    """Fly a preset with every jet holding its start height, heading and speed."""
    loaded = load_preset(preset_id)
    scenario = loaded.scenario
    world = World(scenario)
    config = load_config()
    first = world.states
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

    wind = scenario.environment
    print(scenario.name)
    _print_problems("Warning", loaded.warnings)
    print(f"Wind {wind.wind_mps:g} m/s from {wind.wind_from_deg:g} degrees")
    for carrier in world.carriers:
        print(f"Carrier {carrier.id} supports {carrier.supports}: {carrier.lat}, {carrier.lon}")
    print()
    print(
        "aircraft  time_s      lat      lon   alt_m  heading_deg  speed_mps  ground_mps  "
        "fuel_kg  flown_km"
    )
    for aircraft in scenario.aircraft:
        start = first[aircraft.id]
        for time_s, state in ((0.0, start), (world.sim_time_s, world.states[aircraft.id])):
            flown = distance_m(LatLon(start.lat, start.lon), LatLon(state.lat, state.lon))
            print(
                f"{aircraft.id:8} {time_s:7.1f} {state.lat:8.4f} {state.lon:8.4f} "
                f"{state.alt_m:7.1f} {state.heading_deg:12.1f} {state.speed_mps:10.1f} "
                f"{state.ground_speed_mps:11.1f} {state.fuel_kg:8.1f} {flown / 1000:9.2f}"
            )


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
    step_parser.add_argument("--out", type=Path, default=PLOT_FOLDER, help="folder for the plots")
    validate_parser = commands.add_parser("validate", help="check a scenario file")
    validate_parser.add_argument("file", type=Path)
    run_parser = commands.add_parser("run", help="fly a preset with both jets holding course")
    run_parser.add_argument("preset", choices=PRESET_IDS)
    run_parser.add_argument("--seconds", type=_positive, default=60, help="simulated time")
    args = parser.parse_args(argv)

    try:
        if args.command == "validate":
            return validate_file(args.file)
        if args.command == "run":
            run_preset(args.preset, args.seconds)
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

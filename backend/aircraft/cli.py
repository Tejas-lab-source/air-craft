"""Command line entry point. Run from the backend folder: python -m aircraft.cli fly"""

import argparse
import math
import sys
import time

from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.jsbsim_engine import (
    DEFAULT_DT_S,
    AircraftEngine,
    AircraftState,
    Controls,
    EngineError,
    StartState,
)

PRINT_EVERY_S = 10


def hold_level(state: AircraftState, alt_m: float, throttle: float) -> Controls:
    """Keep the wings level and the height constant. Temporary: milestone 2 replaces this.

    Trim alone is not enough, because the F-16 slowly rolls over when nobody corrects it.
    The numbers are the matching gains from PROJECT.md section 10.
    """
    aileron = -0.02 * state.roll_deg - 0.1 * state.roll_rate_rps
    wanted_climb = 0.15 * (alt_m - state.alt_m)
    elevator = -0.03 * (wanted_climb - state.climb_mps) + 0.3 * state.pitch_rate_rps
    return Controls(
        aileron=max(-1.0, min(1.0, aileron)),
        elevator=max(-1.0, min(1.0, elevator)),
        rudder=0.0,
        throttle=throttle,
    )


def fly(seconds: float, alt_m: float, speed_mps: float, fuel_kg: float) -> None:
    """Fly one F-16 straight and level, printing its state as it goes."""
    start = StartState(lat=14.6, lon=87.2, alt_m=alt_m, heading_deg=90, speed_mps=speed_mps)
    engine = AircraftEngine("f16", start, fuel_kg)
    first = engine.state

    print(f"F-16 level flight: {alt_m:.0f} m, {speed_mps:.0f} m/s, {fuel_kg:.0f} kg of fuel")
    print()
    print("time_s   alt_m  speed_mps  heading_deg     g  fuel_kg  flow_kgps")
    _print_row(first)

    steps = max(1, round(seconds / DEFAULT_DT_S))
    steps_per_row = round(PRINT_EVERY_S / DEFAULT_DT_S)
    max_height_error = 0.0
    wall_start = time.perf_counter()
    for step in range(1, steps + 1):
        state = engine.step(hold_level(engine.state, alt_m, engine.trim_throttle))
        max_height_error = max(max_height_error, abs(state.alt_m - alt_m))
        if step % steps_per_row == 0 or step == steps:
            _print_row(state)
    wall_time = time.perf_counter() - wall_start

    last = engine.state
    distance = distance_m(LatLon(first.lat, first.lon), LatLon(last.lat, last.lon))
    print()
    print(f"Distance flown       {distance / 1000:.2f} km")
    print(f"Fuel used            {first.fuel_kg - last.fuel_kg:.2f} kg")
    print(f"Largest height error {max_height_error:.2f} m")
    print(f"Simulation speed     {last.sim_time_s / wall_time:.0f} x real time")


def _print_row(state: AircraftState) -> None:
    print(
        f"{state.sim_time_s:6.1f} {state.alt_m:7.1f} {state.speed_mps:10.1f} "
        f"{state.heading_deg:12.1f} {state.g:5.2f} {state.fuel_kg:8.1f} "
        f"{state.fuel_flow_kgps:10.3f}"
    )


def _positive(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError(f"must be more than 0, got {text}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aircraft.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    fly_parser = commands.add_parser("fly", help="fly one F-16 straight and level")
    fly_parser.add_argument("--seconds", type=_positive, default=60, help="simulated time")
    fly_parser.add_argument("--alt-m", type=_positive, default=7000, help="height in metres")
    fly_parser.add_argument("--speed-mps", type=_positive, default=250, help="speed in m/s")
    fly_parser.add_argument("--fuel-kg", type=_positive, default=3000, help="fuel in kg")
    args = parser.parse_args(argv)

    try:
        fly(args.seconds, args.alt_m, args.speed_mps, args.fuel_kg)
    except (EngineError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

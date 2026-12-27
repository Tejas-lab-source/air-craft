"""Flies the rules pilot on many generated scenarios. A trained model must beat these results."""

import statistics
from collections.abc import Iterator, Sequence
from multiprocessing import Pool

from aircraft.contracts.evaluation import SeedResult
from aircraft.contracts.scenario import Environment
from aircraft.pilots.rules import RulesPilot, load_rules_config
from aircraft.scenarios.generator import generate_scenario, load_generator_config
from aircraft.simulation.runner import Simulation

VALIDATION_SEEDS = range(1_000_000, 1_000_100)  # PROJECT.md section 16.1


def fly_seed(job: tuple[int, bool, bool]) -> SeedResult:
    """Fly the scenario of one seed. Takes plain data, so it can run in another process."""
    seed, afterburner, calm_air = job
    scenario = generate_scenario(seed, load_generator_config())
    if calm_air:
        calm = Environment(wind_mps=0, wind_from_deg=0)
        scenario = scenario.model_copy(update={"environment": calm})
    simulation = Simulation(scenario, {"A": RulesPilot(load_rules_config())}, seed, afterburner)
    for _ in simulation.messages():
        pass
    result = simulation.result
    (jet,) = result.aircraft
    return SeedResult(
        seed=seed,
        afterburner=afterburner,
        reason=result.reason,
        waypoints_reached=jet.waypoints_reached,
        waypoints_total=jet.waypoints_total,
        time_s=jet.time_s,
        fuel_used_kg=jet.fuel_used_kg,
    )


def fly_baseline(
    seeds: Sequence[int],
    processes: int,
    calm_air: bool = False,
    afterburner_settings: Sequence[bool] = (True, False),
) -> Iterator[SeedResult]:
    """Every seed with the first afterburner setting, then every seed with the next one."""
    jobs = [(seed, afterburner, calm_air) for afterburner in afterburner_settings for seed in seeds]
    with Pool(processes) as pool:
        yield from pool.imap(fly_seed, jobs)


def summary(results: Sequence[SeedResult]) -> str:
    """Totals, then mean, spread and extremes, separately for afterburner allowed and off."""
    lines = [
        "afterburner  finished  waypoints  crashes  other ends        time_s: mean  sd  min  max"
        "    fuel_kg: mean  sd  min  max"
    ]
    for afterburner in (True, False):
        flights = [result for result in results if result.afterburner == afterburner]
        if not flights:
            continue
        finished = sum(result.reason == "all_finished" for result in flights)
        crashes = sum(result.reason == "crashed" for result in flights)
        reached = sum(result.waypoints_reached for result in flights)
        total = sum(result.waypoints_total for result in flights)
        times = _spread([result.time_s for result in flights])
        fuel = _spread([result.fuel_used_kg for result in flights])
        lines.append(
            f"{'allowed' if afterburner else 'off':11}  {finished:3}/{len(flights):<4}  "
            f"{reached:4}/{total:<4}  {crashes:7}  {len(flights) - finished - crashes:10}  "
            f"      {times}        {fuel}"
        )
    return "\n".join(lines)


def _spread(values: list[float]) -> str:
    deviation = statistics.stdev(values) if len(values) > 1 else 0.0
    return f"{statistics.mean(values):12.1f} {deviation:5.1f} {min(values):5.1f} {max(values):6.1f}"

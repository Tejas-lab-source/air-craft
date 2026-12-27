"""Writes the comparison of two or more pilots as a Markdown file with plots and raw results."""

import dataclasses
import json
import statistics
from collections.abc import Callable, Mapping, Sequence
from itertools import pairwise
from pathlib import Path

from aircraft.contracts.scenario import Scenario
from aircraft.control.step_tests import BLUE, GREY, GRID, INK, ORANGE
from aircraft.evaluation.compare import (
    METRICS,
    bootstrap,
    completion_rate,
    crash_rate,
    differences,
    metric_row,
)
from aircraft.evaluation.score import check_gate, fly_track
from aircraft.rl.episode import Summary
from aircraft.rl.tasks import load_stages, make_task
from aircraft.scenarios.generator import load_generator_config
from aircraft.simulation.jsbsim_engine import AircraftState
from aircraft.storage.files import ReportFiles

Results = Mapping[str, Sequence[Summary]]
"""Pilot name to its results, always on the same seeds."""


def write_report(
    files: ReportFiles,
    title: str,
    stage: str,
    reward_version: int,
    results: Results,
    decisions: Sequence[str],
    policies: dict[str, str],
) -> Path:
    """The first pilot is the one that is judged. The others are compared with it."""
    files.text.parent.mkdir(parents=True, exist_ok=True)
    names = list(results)
    candidate, *others = names
    seeds = [summary.seed for summary in results[candidate]]
    lines = [
        f"# {title}",
        "",
        f"Stage {stage}, {len(seeds)} scenarios (seeds {seeds[0]} to {seeds[-1]}), afterburner "
        f"{'allowed' if load_stages().afterburner else 'off'}, waypoint reward version "
        f"{reward_version} for every pilot.",
        "",
        "## Results",
        "",
        "Mean (spread), then the worst case. Spread is one standard deviation. For speeds and "
        "distances, the lowest value is shown.",
        "",
        "| | " + " | ".join(names) + " |",
        "|---" * (len(names) + 1) + "|",
        _row("Courses completed", [f"{completion_rate(results[n]):.0%}" for n in names]),
        _row("Crash rate", [f"{crash_rate(results[n]):.0%}" for n in names]),
        *(_row(metric[0], [metric_row(metric, results[n]) for n in names]) for metric in METRICS),
        _row(
            f"Gate of stage {stage}",
            [_gate(stage, results[n], results.get("tuned_rules")) for n in names],
        ),
        "",
        f"## {candidate} minus the others",
        "",
        "Mean difference on the same scenarios, with its 95% bootstrap interval. If the interval "
        "contains 0, the difference may be chance.",
        "",
        "| Compared with | Reward | Reward with honest fuel | Time (s) | Fuel (kg) "
        "| Honest fuel (kg) | Better reward on |",
        "|---" * 7 + "|",
    ]
    for other in others:
        better = sum(value > 0 for value in differences(results[candidate], results[other]))
        lines.append(
            f"| {other} | "
            + " | ".join(
                _interval(results, candidate, other, field, digits)
                for field, digits in (
                    ("reward", 2),
                    ("honest_reward", 2),
                    ("time_s", 1),
                    ("fuel_used_kg", 1),
                    ("fuel_needed_kg", 1),
                )
            )
            + f" | {better} of {len(seeds)} |"
        )
    if decisions:
        lines += ["", "## Decision (PROJECT.md section 16.3)", "", *decisions]

    lines += ["", "## In which conditions", "", _conditions(results, candidate, others[0], stage)]
    _plot_differences(results, candidate, others[0], files.differences)
    lines += ["", "![Difference on every scenario](differences.png)", ""]
    example = _middle_scenario(results, candidate, others[0])
    _plot_flight(
        {name: fly_track(stage, example, policies[name]) for name in (candidate, others[0])},
        f"Seed {example}",
        files.flight,
    )
    lines += [
        "## One flight next to the other",
        "",
        f"Seed {example}, the scenario with the middle difference, so neither the best nor the "
        "worst case.",
        "",
        "![One flight of both pilots](flight.png)",
        "",
    ]
    files.text.write_text("\n".join(lines), encoding="utf-8")
    raw = {name: [dataclasses.asdict(s) for s in summaries] for name, summaries in results.items()}
    files.results.write_text(json.dumps(raw), encoding="utf-8")
    return files.text


def _row(name: str, cells: list[str]) -> str:
    return f"| {name} | " + " | ".join(cells) + " |"


def _gate(stage: str, summaries: Sequence[Summary], tuned_rules: Sequence[Summary] | None) -> str:
    if stage == "3" and tuned_rules is None:
        return "needs tuned_rules"
    return "passed" if check_gate(stage, summaries, tuned_rules).passed else "not passed"


def _interval(results: Results, candidate: str, other: str, field: str, digits: int) -> str:
    values = differences(results[candidate], results[other], lambda s: float(getattr(s, field)))
    interval = bootstrap(values)
    return (
        f"{interval.mean:+.{digits}f} ({interval.low:+.{digits}f} to {interval.high:+.{digits}f})"
    )


def _scenario(stage: str, seed: int) -> Scenario:
    config = load_stages()
    return make_task(config.stages[stage], seed, load_generator_config(), config.hold).scenario


def _conditions(results: Results, candidate: str, other: str, stage: str) -> str:
    """Split the scenarios in two halves, in several ways, and compare the halves."""
    values = differences(results[candidate], results[other])
    scenarios = [_scenario(stage, summary.seed) for summary in results[candidate]]

    def climbs(scenario: Scenario) -> float:
        heights = [scenario.aircraft[0].start.alt_m]
        heights += [waypoint.alt_m for waypoint in scenario.task.courses["A"]]
        return sum(max(0.0, b - a) for a, b in pairwise(heights))

    splits = (
        ("Wind", "m/s", [s.environment.wind_mps for s in scenarios]),
        ("Fuel at the start", "kg", [s.aircraft[0].fuel_kg for s in scenarios]),
        ("Start height", "m", [s.aircraft[0].start.alt_m for s in scenarios]),
        ("Climbs in the course", "m", [climbs(s) for s in scenarios]),
    )
    lines = [
        f"Reward of {candidate} minus {other}, for the lower and the upper half of the scenarios.",
        "",
        "| Condition | Split at | Lower half | Upper half |",
        "|---|---|---|---|",
    ]
    for name, unit, amounts in splits:
        middle = statistics.median(amounts)
        halves = (
            [v for v, amount in zip(values, amounts, strict=True) if amount <= middle],
            [v for v, amount in zip(values, amounts, strict=True) if amount > middle],
        )
        cells = []
        for half in halves:
            interval = bootstrap(half or [0.0])
            cells.append(f"{interval.mean:+.2f} ({interval.low:+.2f} to {interval.high:+.2f})")
        lines.append(f"| {name} | {middle:.0f} {unit} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines)


def _middle_scenario(results: Results, candidate: str, other: str) -> int:
    values = differences(results[candidate], results[other])
    order = sorted(range(len(values)), key=lambda index: values[index])
    return results[candidate][order[len(order) // 2]].seed


def _plot_differences(results: Results, candidate: str, other: str, path: Path) -> None:
    from matplotlib.figure import Figure

    values = sorted(differences(results[candidate], results[other]))
    figure = Figure(figsize=(10, 4.5), layout="constrained")
    axes = figure.subplots()
    colours = [BLUE if value > 0 else ORANGE for value in values]
    axes.bar(range(1, len(values) + 1), values, color=colours, width=0.8)
    axes.axhline(0, color=GREY, lw=1)
    axes.set_title(
        f"Reward of {candidate} minus {other}, one bar for each scenario, sorted",
        loc="left",
        fontsize=12,
        color=INK,
    )
    axes.set_xlabel(f"Blue: {candidate} scored more. Orange: {other} scored more.", color=GREY)
    axes.grid(axis="y", color=GRID, lw=0.8)
    axes.set_axisbelow(True)
    axes.spines[:].set_visible(False)
    axes.tick_params(colors=GREY, length=0)
    figure.savefig(path, dpi=110, facecolor="white")


def _plot_flight(tracks: dict[str, list[AircraftState]], title: str, path: Path) -> None:
    from matplotlib.figure import Figure

    figure = Figure(figsize=(12, 9), layout="constrained")
    figure.suptitle(title, color=INK, fontsize=15)
    panels: tuple[tuple[str, Callable[[AircraftState, AircraftState], float]], ...] = (
        ("Height (m)", lambda s, first: s.alt_m),
        ("Speed through the air (m/s)", lambda s, first: s.speed_mps),
        ("Throttle", lambda s, first: s.throttle),
        ("Fuel used (kg)", lambda s, first: first.fuel_kg - s.fuel_kg),
    )
    all_axes = figure.subplots(4, 1, sharex=True)
    for axes, (name, value) in zip(all_axes, panels, strict=True):
        for (label, states), colour in zip(tracks.items(), (BLUE, ORANGE), strict=True):
            axes.plot(
                [state.sim_time_s for state in states],
                [value(state, states[0]) for state in states],
                color=colour,
                lw=1.8,
                label=label,
            )
        axes.set_title(name, loc="left", fontsize=11, color=INK)
        axes.grid(color=GRID, lw=0.8)
        axes.set_axisbelow(True)
        axes.spines[:].set_visible(False)
        axes.tick_params(colors=GREY, length=0)
    all_axes[-1].set_xlabel("Time (s)", color=GREY)
    handles, labels = all_axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncols=2, frameon=False)
    figure.savefig(path, dpi=110, facecolor="white")

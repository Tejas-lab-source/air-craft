"""Step tests: ask the Flight Controller for a sudden change and measure how well it responds.

Each test is flown twice, with the afterburner allowed and with it off, so the two can be compared.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aircraft.control.flight_controller import ControllerConfig, FlightController, Target
from aircraft.simulation.geo import shortest_turn, wrap_360
from aircraft.simulation.jsbsim_engine import (
    DEFAULT_DT_S,
    AircraftEngine,
    AircraftState,
    StartState,
)

ALT_TOLERANCE_M = 20
HEADING_TOLERANCE_DEG = 1
SPEED_TOLERANCE_MPS = 2

BLUE, ORANGE = "#257de0", "#f47230"  # still different to colour-blind readers
INK, GREY, GRID = "#191919", "#666666", "#e4e4e4"


@dataclass(frozen=True, slots=True)
class StepTest:
    """A steady start, and the change asked for at time 0."""

    name: str
    title: str
    alt_change_m: float = 0
    heading_change_deg: float = 0
    speed_change_mps: float = 0
    alt_m: float = 7000
    speed_mps: float = 250
    heading_deg: float = 90
    fuel_kg: float = 3000
    seconds: float = 90

    @property
    def target(self) -> Target:
        return Target(
            alt_m=self.alt_m + self.alt_change_m,
            heading_deg=wrap_360(self.heading_deg + self.heading_change_deg),
            speed_mps=self.speed_mps + self.speed_change_mps,
        )


STEP_TESTS = (
    StepTest("hold", "Hold level", seconds=150),
    StepTest("climb", "Climb 1,000 m", alt_change_m=1000),
    StepTest("descend", "Descend 1,000 m", alt_change_m=-1000),
    StepTest("turn_right", "Turn right 90 degrees", heading_change_deg=90),
    StepTest("turn_left", "Turn left 90 degrees", heading_change_deg=-90),
    StepTest("faster", "30 m/s faster", speed_change_mps=30),
    StepTest(
        "combined",
        "Climb 1,000 m, turn right 90 degrees, 30 m/s faster",
        alt_change_m=1000,
        heading_change_deg=90,
        speed_change_mps=30,
    ),
    StepTest("north_right", "Turn right from 350 to 10", heading_deg=350, heading_change_deg=20),
    StepTest("north_left", "Turn left from 10 to 350", heading_deg=10, heading_change_deg=-20),
    StepTest("high_climb", "Climb from 9,000 to 12,000 m", alt_m=9000, alt_change_m=3000),
)


@dataclass(frozen=True, slots=True)
class StepResult:
    """One flown step test. Settling times are None when the target was not held at the end."""

    test: StepTest
    states: list[AircraftState]
    limits: frozenset[str]
    alt_settle_s: float | None
    heading_settle_s: float | None
    speed_settle_s: float | None
    alt_overshoot_m: float
    """How far past the target it went; with no height change, the largest height error."""
    climb_swing_mps: float
    """Difference between highest and lowest climb rate in the last 10 s: 0 means steady."""

    @property
    def fuel_used_kg(self) -> float:
        return self.test.fuel_kg - self.states[-1].fuel_kg

    @property
    def max_g(self) -> float:
        return max(state.g for state in self.states)

    @property
    def max_aoa_deg(self) -> float:
        return max(state.aoa_deg for state in self.states)

    @property
    def max_sideslip_deg(self) -> float:
        return max(abs(state.sideslip_deg) for state in self.states)


def run_step_test(test: StepTest, config: ControllerConfig, afterburner: bool = True) -> StepResult:
    """Fly one step test from a trimmed start."""
    start = StartState(14.6, 87.2, test.alt_m, test.heading_deg, test.speed_mps)
    engine = AircraftEngine("f16", start, test.fuel_kg)
    controller = FlightController(config, engine.trim_throttle, afterburner)
    target = test.target

    states = [engine.state]
    limits: set[str] = set()
    for _ in range(round(test.seconds / DEFAULT_DT_S)):
        output = controller.step(target, engine.state)
        limits.update(output.limits)
        states.append(engine.step(output.controls))

    if test.alt_change_m == 0:
        overshoot = max(abs(s.alt_m - target.alt_m) for s in states)
    else:
        side = 1 if test.alt_change_m > 0 else -1
        overshoot = max(0.0, max(side * (s.alt_m - target.alt_m) for s in states))
    final_climbs = [s.climb_mps for s in states[-round(10 / DEFAULT_DT_S) :]]

    return StepResult(
        test=test,
        states=states,
        limits=frozenset(limits),
        alt_settle_s=_settle(states, lambda s: s.alt_m - target.alt_m, ALT_TOLERANCE_M),
        heading_settle_s=_settle(
            states,
            lambda s: shortest_turn(s.heading_deg, target.heading_deg),
            HEADING_TOLERANCE_DEG,
        ),
        speed_settle_s=_settle(
            states, lambda s: s.speed_mps - target.speed_mps, SPEED_TOLERANCE_MPS
        ),
        alt_overshoot_m=overshoot,
        climb_swing_mps=max(final_climbs) - min(final_climbs),
    )


def _settle(
    states: list[AircraftState], error: Callable[[AircraftState], float], tolerance: float
) -> float | None:
    """The time after which the error stays inside the tolerance until the end."""
    for index in range(len(states) - 1, -1, -1):
        if abs(error(states[index])) > tolerance:
            return None if index == len(states) - 1 else states[index + 1].sim_time_s
    return 0.0


def save_plot(with_afterburner: StepResult, without: StepResult, folder: Path) -> Path:
    """Draw one step test, with the afterburner allowed and off."""
    test = with_afterburner.test
    path = folder / f"{test.name}.png"
    runs = {"Afterburner allowed": with_afterburner.states, "Afterburner off": without.states}
    draw_flights(test.title, test.target, runs, path)
    return path


def draw_flights(
    title: str, target: Target, runs: dict[str, list[AircraftState]], path: Path
) -> None:
    """Compare up to two flights with the same start and target: six values over time."""
    # Imported here because it is slow to load and only this function needs it.
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter

    first = next(iter(runs.values()))[0]
    start_heading = first.heading_deg

    def heading(state: AircraftState) -> float:
        # Continuous across north, so 350 to 10 is not drawn as a jump.
        return start_heading + shortest_turn(start_heading, state.heading_deg)

    final_heading = start_heading + shortest_turn(start_heading, target.heading_deg)
    # Title, value to draw, target line, smallest range to show (so tiny errors look tiny).
    panels: list[tuple[str, Callable[[AircraftState], float], float | None, float]] = [
        ("Height (m)", lambda s: s.alt_m, target.alt_m, 50),
        ("Heading (degrees)", heading, final_heading, 5),
        ("Speed (m/s)", lambda s: s.speed_mps, target.speed_mps, 5),
        ("Bank (degrees, + is right)", lambda s: s.roll_deg, None, 10),
        ("Throttle (above 0.5 is afterburner)", lambda s: s.throttle, None, 1.1),
        ("Fuel used (kg)", lambda s: first.fuel_kg - s.fuel_kg, None, 5),
    ]
    styles = ((BLUE, "-"), (ORANGE, (0, (5, 2))))

    figure = Figure(figsize=(12, 9), layout="constrained")
    figure.suptitle(title, color=INK, fontsize=15)
    all_axes = figure.subplots(3, 2, sharex=True).flat
    for axes, (name, value, target_value, smallest_range) in zip(all_axes, panels, strict=True):
        if target_value is not None:
            axes.axhline(target_value, color=GREY, lw=1.5, ls=(0, (4, 3)), label="Target")
        for (label, states), (colour, style) in zip(runs.items(), styles, strict=False):
            # About 10 points a second is plenty for a plot.
            step = max(1, round(0.1 / (states[1].sim_time_s - states[0].sim_time_s)))
            shown = states[::step]
            times = [s.sim_time_s for s in shown]
            axes.plot(times, [value(s) for s in shown], color=colour, lw=2, ls=style, label=label)
        low, high = axes.get_ylim()
        if high - low < smallest_range:
            middle = 0.5 if name.startswith("Throttle") else (low + high) / 2
            axes.set_ylim(middle - smallest_range / 2, middle + smallest_range / 2)
        axes.set_title(name, loc="left", fontsize=11, color=INK)
        axes.grid(color=GRID, lw=0.8)
        axes.tick_params(colors=GREY, length=0)
        axes.ticklabel_format(axis="y", useOffset=False)
        axes.spines[:].set_visible(False)
        axes.set_axisbelow(True)
        if name.startswith("Heading"):
            axes.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{wrap_360(y):g}"))
        if name.startswith(("Throttle", "Fuel")):
            axes.set_xlabel("Time (s)", color=GREY)
    handles, labels = figure.axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncols=3, frameon=False)

    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=110, facecolor="white")

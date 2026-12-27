"""Draws the learning curves of a training job."""

from pathlib import Path
from typing import Any

from aircraft.control.step_tests import BLUE, GREY, GRID, INK, ORANGE

Lines = list[dict[str, Any]]


def save_curves(title: str, lines: Lines, gate_needed: float, path: Path) -> None:
    """Six small charts over the number of decisions the network has learned from."""
    # Imported here because it is slow to load and only this function needs it.
    from matplotlib.figure import Figure

    updates = [line for line in lines if line["type"] == "update"]
    validations = [line for line in lines if line["type"] == "validation"]
    # Title, lines to use, field, colour, reference value with its name.
    charts: list[tuple[str, Lines, str, str, tuple[float, str] | None]] = [
        (
            "Validation: share that the gate asks for",
            validations,
            "gate_share",
            BLUE,
            (gate_needed, "Gate"),
        ),
        ("Validation: reward per flight", validations, "mean_reward", BLUE, None),
        ("Training: reward per episode", updates, "mean_reward", ORANGE, None),
        ("Training: share of failed episodes", updates, "crash_rate", ORANGE, None),
        ("How much the network tries out (action spread)", updates, "action_spread", ORANGE, None),
        (
            "How well it predicts its points (explained variance)",
            updates,
            "explained_variance",
            ORANGE,
            None,
        ),
    ]
    figure = Figure(figsize=(12, 9), layout="constrained")
    figure.suptitle(title, color=INK, fontsize=15)
    for axes, (name, source, field, colour, reference) in zip(
        figure.subplots(3, 2, sharex=True).flat, charts, strict=True
    ):
        points = [(line["steps"] / 1e6, line[field]) for line in source if field in line]
        if reference is not None:
            axes.axhline(reference[0], color=GREY, lw=1.5, ls=(0, (4, 3)))
            axes.annotate(
                f"{reference[1]} {reference[0]:.0%}",
                (0, reference[0]),
                xytext=(4, -14),
                textcoords="offset points",
                color=INK,
            )
        axes.plot(*zip(*points, strict=True) if points else ([], []), color=colour, lw=2)
        if field in ("gate_share", "crash_rate"):
            axes.set_ylim(-0.03, 1.08)
        axes.set_title(name, loc="left", fontsize=11, color=INK)
        axes.grid(color=GRID, lw=0.8)
        axes.tick_params(colors=GREY, length=0)
        axes.spines[:].set_visible(False)
        axes.set_axisbelow(True)
        if field in ("action_spread", "explained_variance"):
            axes.set_xlabel("Decisions learned from (millions)", color=GREY)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=110, facecolor="white")

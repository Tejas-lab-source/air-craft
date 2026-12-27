"""A map of one recorded run, seen from above."""

import math
from collections.abc import Iterable
from pathlib import Path

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Carrier, Position
from aircraft.contracts.snapshot import Contact, Snapshot
from aircraft.recording.reader import Recording
from aircraft.simulation.geo import LatLon, destination, to_local

COLOURS: dict[AircraftId, str] = {"A": "#257de0", "B": "#f47230"}  # safe for colour-blind readers
INK, GREY, GRID = "#191919", "#666666", "#e4e4e4"


def save_map(recording: Recording, path: Path) -> None:
    """Draw paths, waypoints, ship coverage and the contacts that each jet received."""
    # Imported here because it is slow to load and only this function needs it.
    from matplotlib.figure import Figure

    scenario = recording.header.scenario
    centre = LatLon(scenario.map.center.lat, scenario.map.center.lon)
    snapshots = [message for message in recording.messages if isinstance(message, Snapshot)]

    def km(points: Iterable[Position | Contact | LatLon]) -> tuple[list[float], list[float]]:
        local = [to_local(centre, LatLon(point.lat, point.lon)) for point in points]
        return [place.east_m / 1000 for place in local], [place.north_m / 1000 for place in local]

    width, height = scenario.map.width_km, scenario.map.height_km
    figure = Figure(figsize=(12, 12 * height / width + 1.2), layout="constrained")
    axes = figure.subplots()
    axes.set_title(scenario.name, loc="left", color=INK, fontsize=14)

    for carrier in scenario.carriers:
        axes.plot(*km([carrier]), marker="^", ms=11, color=INK, ls="", label="Support ship")
        axes.annotate(
            f"{carrier.id} helps {carrier.supports}",
            (km([carrier])[0][0], km([carrier])[1][0]),
            xytext=(8, -14),
            textcoords="offset points",
            color=INK,
        )
        for radius_km, style, name in (
            (carrier.radar_km, "-", "Coverage"),
            (carrier.datalink_km, (0, (2, 3)), "Data link"),
        ):
            if radius_km is not None:
                axes.plot(
                    *km(_circle(carrier, radius_km)),
                    color=GREY,
                    lw=1.2,
                    ls=style,
                    label=f"{name} ({radius_km:g} km)",
                )

    for index, jet in enumerate(scenario.aircraft):
        colour = COLOURS[jet.id]
        path_points = [
            LatLon(s.aircraft[index].lat, s.aircraft[index].lon) for s in snapshots[::15]
        ]
        axes.plot(*km(path_points), color=colour, lw=2, label=f"{jet.id}: path")
        axes.plot(*km([jet.start]), marker="o", ms=9, color=colour, ls="", mec="white", mew=1.5)
        axes.annotate(
            f"{jet.id} starts",
            (km([jet.start])[0][0], km([jet.start])[1][0]),
            xytext=(-8, 10),
            textcoords="offset points",
            ha="right",
            color=INK,
        )
        course = scenario.task.courses[jet.id]
        axes.plot(
            *km(course),
            marker="s",
            ms=9,
            mfc="white",
            mec=colour,
            mew=2,
            ls="",
            label=f"{jet.id}: waypoints",
        )
        for number, (east, north) in enumerate(zip(*km(course), strict=True)):
            axes.annotate(
                str(number),
                (east, north),
                xytext=(0, 9),
                textcoords="offset points",
                ha="center",
                color=INK,
            )
        for source, marker in (("own", "+"), ("carrier", "x")):
            contacts = {
                (contact.lat, contact.lon): contact
                for snapshot in snapshots
                for contact in snapshot.aircraft[index].contacts
                if contact.source == source
            }
            if contacts:
                axes.plot(
                    *km(contacts.values()),
                    marker=marker,
                    ms=6,
                    color=colour,
                    ls="",
                    alpha=0.7,
                    label=f"{jet.id} saw this ({source} radar)"
                    if source == "own"
                    else f"{jet.id} saw this (ship radar)",
                )

    axes.set_xlim(-width / 2, width / 2)
    axes.set_ylim(-height / 2, height / 2)
    axes.set_aspect("equal")
    axes.set_xlabel("km east of the map centre", color=GREY)
    axes.set_ylabel("km north of the map centre", color=GREY)
    axes.grid(color=GRID, lw=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(colors=GREY, length=0)
    axes.spines[:].set_color(GRID)
    handles, labels = axes.get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncols=5, frameon=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=110, facecolor="white")


def _circle(carrier: Carrier, radius_km: float) -> list[LatLon]:
    centre = LatLon(carrier.lat, carrier.lon)
    steps = 180
    return [
        destination(centre, math.degrees(2 * math.pi * i / steps), radius_km * 1000)
        for i in range(steps + 1)
    ]

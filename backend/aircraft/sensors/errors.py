"""What happens between seeing a target and knowing about it: noise, delay and memory."""

import math
import random
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message
from aircraft.contracts.snapshot import Contact
from aircraft.simulation.geo import LatLon, LocalPosition, distance_m, from_local
from aircraft.simulation.jsbsim_engine import DEFAULT_DT_S, AircraftState

CONFIG_FILE = Path(__file__).parents[3] / "config" / "sensors.v1.json"

Source = Literal["own", "carrier"]
Positive = Annotated[float, Field(gt=0)]
NotNegative = Annotated[float, Field(ge=0)]


class SensorQuality(Message):
    update_every_s: Positive
    delay_s: NotNegative
    error_m: NotNegative
    """One standard deviation, separately for east, north and height."""


class Jamming(Message):
    """Applies to a jet's own radar when the scenario marks it as jammed."""

    range_factor: NotNegative
    error_factor: NotNegative
    miss_chance: Annotated[float, Field(ge=0, le=1)]


class SensorConfig(Message):
    version: Literal[1]
    own: SensorQuality
    carrier: SensorQuality
    drop_after_s: Positive
    jamming: Jamming


def load_sensor_config(path: Path = CONFIG_FILE) -> SensorConfig:
    return SensorConfig.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class Track:
    """What a jet knows about a target from one source."""

    contact: Contact
    closing_speed_mps: float
    """Positive when the distance shrinks. Worked out from reports, never from the truth."""


@dataclass(frozen=True, slots=True)
class _Report:
    step: int  # when the target was measured, not when the report arrived
    place: LatLon
    alt_m: float
    distance_m: float  # from where the jet itself was at that moment


class Sensor:
    """One source of contacts for one jet. It has its own random numbers."""

    def __init__(
        self,
        source: Source,
        quality: SensorQuality,
        miss_chance: float,
        drop_after_s: float,
        random_stream: str,
    ) -> None:
        self.source: Source = source
        self._quality = quality
        self._miss_chance = miss_chance
        self._every_steps = max(1, round(quality.update_every_s / DEFAULT_DT_S))
        self._delay_steps = round(quality.delay_s / DEFAULT_DT_S)
        self._drop_steps = round(drop_after_s / DEFAULT_DT_S)
        self._random = random.Random(random_stream)
        self._on_the_way: deque[_Report] = deque()
        self._reports: deque[_Report] = deque()  # oldest first

    def is_due(self, step: int) -> bool:
        return step % self._every_steps == 0

    def measure(self, step: int, own: AircraftState, seen: AircraftState | None) -> None:
        """Take one measurement. `seen` is None when there is nothing to see."""
        # Always the same four numbers, whatever is seen. Otherwise an unseen jet could change
        # the errors of later reports, and a pilot could notice it.
        east, north, up = (self._random.gauss(0, self._quality.error_m) for _ in range(3))
        missed = self._random.random() < self._miss_chance
        if seen is None or missed:
            return
        place = from_local(LatLon(seen.lat, seen.lon), LocalPosition(east, north))
        alt_m = seen.alt_m + up
        surface_m = distance_m(LatLon(own.lat, own.lon), place)
        distance = math.hypot(surface_m, alt_m - own.alt_m)
        self._on_the_way.append(_Report(step, place, alt_m, distance))

    def deliver(self, step: int) -> None:
        """Hand over reports whose delay has passed, and forget the ones that are too old."""
        while self._on_the_way and step - self._on_the_way[0].step >= self._delay_steps:
            self._reports.append(self._on_the_way.popleft())
        while self._reports and step - self._reports[0].step > self._drop_steps:
            self._reports.popleft()

    @property
    def has_contact(self) -> bool:
        return bool(self._reports)

    def track(self, step: int) -> Track | None:
        """The newest report, or None when there is no contact."""
        if not self._reports:
            return None
        newest = self._reports[-1]
        contact = Contact(
            id="T1",
            source=self.source,
            lat=newest.place.lat,
            lon=newest.place.lon,
            alt_m=newest.alt_m,
            age_s=(step - newest.step) * DEFAULT_DT_S,
            error_m=self._quality.error_m,
        )
        return Track(contact, self._closing_speed())

    def _closing_speed(self) -> float:
        """Slope of the best straight line through all remembered distances.

        Using only the last two reports would mostly show their errors: about 280 m/s for a
        carrier. With fewer than two reports the speed is unknown, so it is 0.
        """
        if len(self._reports) < 2:
            return 0.0
        times = [report.step * DEFAULT_DT_S for report in self._reports]
        distances = [report.distance_m for report in self._reports]
        mean_time = sum(times) / len(times)
        mean_distance = sum(distances) / len(distances)
        both = sum(
            (t - mean_time) * (d - mean_distance) for t, d in zip(times, distances, strict=True)
        )
        return -both / sum((t - mean_time) ** 2 for t in times)

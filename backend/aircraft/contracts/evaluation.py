"""Saved results of flying a pilot on many scenarios."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import Message
from aircraft.contracts.recording import EndReason

NotNegative = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]


class SeedResult(Message):
    """One generated scenario, flown once."""

    seed: Count
    afterburner: bool
    reason: EndReason
    waypoints_reached: Count
    waypoints_total: Count
    time_s: NotNegative
    fuel_used_kg: NotNegative


class BaselineReport(Message):
    version: Literal[1]
    pilot: str
    calm_air: bool
    """True when the wind of the scenarios was switched off."""
    git_commit: str | None
    results: tuple[SeedResult, ...]

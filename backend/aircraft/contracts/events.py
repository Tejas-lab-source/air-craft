"""Things that happened in a run, and error replies (section 8.5)."""

from typing import Annotated, Literal

from pydantic import Field

from aircraft.contracts.base import AircraftId, Message

EventName = Literal[
    "waypoint_reached",
    "course_finished",
    "contact_found",
    "contact_lost",
    "carrier_link_lost",
    "carrier_link_restored",
    "too_close",
    "fuel_low",
    "fuel_empty",
    "limit_exceeded",
    "left_map",
    "crashed",
    "run_ended",
]


class Event(Message):
    type: Literal["event"]
    sim_time_s: Annotated[float, Field(ge=0)]
    name: EventName
    aircraft: AircraftId | None = None
    """None when the event is about the whole run."""
    waypoint: Annotated[int, Field(ge=0)] | None = None


class ErrorReply(Message):
    error: str
    field: str | None = None
    """Where the problem is, such as aircraft[1].fuel_kg. None when it is not about one field."""
    message: str

"""Rules shared by every message."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

AircraftId = Literal["A", "B"]
SafeId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
"""An ID that can become part of a file name without any path tricks."""
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Heading = Annotated[float, Field(ge=0, le=360)]


class Message(BaseModel):
    """Unknown fields, text in place of numbers, NaN and infinity are all rejected."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        allow_inf_nan=False,
        protected_namespaces=(),  # allows our own names that start with "model_"
    )

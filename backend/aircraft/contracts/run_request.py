"""The request that starts a run (section 8.2)."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from aircraft.contracts.base import AircraftId, Message, SafeId

RunSpeed = Annotated[float, Field(ge=0.5, le=8)]


class ModelPilotChoice(Message):
    type: Literal["model"]
    model_id: SafeId


class RulesPilotChoice(Message):
    type: Literal["rules"]


class HumanPilotChoice(Message):
    type: Literal["human"]


PilotChoice = Annotated[
    ModelPilotChoice | RulesPilotChoice | HumanPilotChoice, Field(discriminator="type")
]


class RunRequest(Message):
    scenario_id: SafeId
    seed: Annotated[int, Field(ge=0)]
    speed: RunSpeed
    pilots: Annotated[dict[AircraftId, PilotChoice], Field(min_length=1)]

    @model_validator(mode="after")
    def _a_human_flies_in_real_time(self) -> Self:
        has_human = any(pilot.type == "human" for pilot in self.pilots.values())
        if has_human and self.speed != 1:
            raise ValueError("speed must be 1 when a human is flying")
        return self

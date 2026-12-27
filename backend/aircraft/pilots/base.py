"""What every pilot looks like (PROJECT.md section 13.1)."""

from dataclasses import dataclass
from typing import Protocol

from aircraft.contracts.scenario import MapArea
from aircraft.control.flight_controller import AssistTarget, Target
from aircraft.rl.observation import Action, Goal, ObservationVector, build_observation
from aircraft.sensors.suite import Tracks
from aircraft.simulation.jsbsim_engine import AircraftState, Controls

Decision = Target | AssistTarget | Controls
"""Two kinds of target for the Flight Controller, or stick and throttle directly."""


@dataclass(frozen=True, slots=True)
class Observation:
    """Everything a pilot may know. The other jet appears only as radar tracks."""

    own: AircraftState
    goal: Goal
    tracks: Tracks
    area: MapArea
    previous_action: Action = (0.0, 0.0, 0.0)

    def vector(self) -> ObservationVector:
        """The same knowledge as the 42 numbers a trained model reads."""
        return build_observation(self.own, self.goal, self.previous_action, self.tracks, self.area)


class Pilot(Protocol):
    """Decides 10 times a second."""

    def reset(self, seed: int) -> None:
        """Forget everything and get ready for a new run."""

    def decide(self, observation: Observation) -> Decision:
        """Where to fly until the next decision."""

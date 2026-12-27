"""A trained network as a pilot. Its weights never change while it flies."""

from collections.abc import Callable
from dataclasses import replace

from aircraft.control.flight_controller import Target, load_config
from aircraft.pilots.base import Observation
from aircraft.rl.action import to_target
from aircraft.rl.observation import Action, ObservationVector

Network = Callable[[ObservationVector], Action]
"""From the 42 numbers to the 3 actions, always the same answer for the same numbers."""


class ModelPilot:
    def __init__(self, network: Network) -> None:
        self._network = network
        self._limits = load_config()
        self.reset(0)

    def reset(self, seed: int) -> None:
        """The network uses no random numbers, so the seed changes nothing."""
        self.last_action: Action = (0.0, 0.0, 0.0)

    def decide(self, observation: Observation) -> Target:
        """The network also sees its own last action, as it did in training."""
        seen = replace(observation, previous_action=self.last_action)
        self.last_action = self._network(seen.vector())
        return to_target(self.last_action, observation.own, self._limits)

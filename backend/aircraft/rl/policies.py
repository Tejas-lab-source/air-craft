"""Everything that can fly a scored episode, chosen by name."""

import random
from collections.abc import Callable
from pathlib import Path

from aircraft.control.flight_controller import Target, load_config
from aircraft.pilots.base import Observation
from aircraft.pilots.model import ModelPilot
from aircraft.pilots.rules import TUNED_FILE, RulesConfig, RulesPilot, load_rules_config
from aircraft.rl.action import to_action, to_target
from aircraft.rl.observation import Action

Policy = Callable[[Observation], tuple[Target, Action]]
"""What to fly, and the action that is scored for smoothness."""


def rules_policy(config: RulesConfig) -> Policy:
    """The rules pilot. It sets targets directly, without the limits of the actions."""
    pilot = RulesPilot(config)

    def choose(observation: Observation) -> tuple[Target, Action]:
        target = pilot.decide(observation)
        return target, to_action(target, observation.own)

    return choose


def rules_as_actions_policy() -> Policy:
    """The rules pilot squeezed through the action format: the proof that the AI could do it too."""
    pilot, limits = RulesPilot(load_rules_config()), load_config()

    def choose(observation: Observation) -> tuple[Target, Action]:
        action = to_action(pilot.decide(observation), observation.own)
        return to_target(action, observation.own, limits), action

    return choose


def random_policy(seed: int) -> Policy:
    rng, limits = random.Random(f"{seed}/random policy"), load_config()

    def choose(observation: Observation) -> tuple[Target, Action]:
        action = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
        return to_target(action, observation.own, limits), action

    return choose


def model_policy(policy_file: Path) -> Policy:
    from aircraft.rl.network import load_network  # needs PyTorch, which is slow to load

    pilot = ModelPilot(load_network(policy_file))

    def choose(observation: Observation) -> tuple[Target, Action]:
        target = pilot.decide(observation)
        return target, pilot.last_action

    return choose


def make_policy(name: str, seed: int) -> Policy:
    """`name` is rules, rules@<speed>, tuned_rules, rules_as_actions, random, or a policy file."""
    if name == "rules":
        return rules_policy(load_rules_config())
    if name == "tuned_rules":
        return rules_policy(load_rules_config(TUNED_FILE))
    if name.startswith("rules@"):
        speed = {"speed_mps": float(name.removeprefix("rules@"))}
        return rules_policy(load_rules_config().model_copy(update=speed))
    if name == "rules_as_actions":
        return rules_as_actions_policy()
    if name == "random":
        return random_policy(seed)
    return model_policy(Path(name))

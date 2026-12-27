"""The training environment for Gymnasium. One step is one decision: 0.1 s, or 12 physics steps."""

from typing import Any, SupportsFloat

import gymnasium
import numpy as np
from numpy.typing import NDArray

from aircraft.control.flight_controller import load_config
from aircraft.rl.action import ACTION_SIZE, to_target
from aircraft.rl.episode import FAILURES, Episode
from aircraft.rl.observation import OBSERVATION_SIZE, Action, ObservationVector
from aircraft.rl.reward import WaypointReward, load_hold_reward, load_waypoint_reward
from aircraft.rl.tasks import TRAINING_SEEDS, load_stages, make_task
from aircraft.scenarios.generator import load_generator_config

ActionVector = NDArray[np.float32]


class FlightEnv(gymnasium.Env[ObservationVector, ActionVector]):
    """Every episode is a new scenario from the training seeds."""

    metadata = {"render_modes": []}  # noqa: RUF012  (Gymnasium asks for exactly this)

    def __init__(
        self,
        stage: str,
        reward: WaypointReward | None = None,
        scenarios: range = TRAINING_SEEDS,
    ) -> None:
        if not (scenarios and scenarios[0] in TRAINING_SEEDS and scenarios[-1] in TRAINING_SEEDS):
            raise ValueError("A pilot may only learn from the training seeds")
        self._scenarios = scenarios
        self.observation_space = gymnasium.spaces.Box(-1, 1, (OBSERVATION_SIZE,), np.float32)
        self.action_space = gymnasium.spaces.Box(-1, 1, (ACTION_SIZE,), np.float32)
        self._config = load_stages()
        self._stage = self._config.stages[stage]
        self._generator = load_generator_config()
        self._limits = load_config()
        self._rewards = (
            reward or load_waypoint_reward(self._config.waypoint_reward_version),
            load_hold_reward(),
        )
        self._episode: Episode | None = None

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[ObservationVector, dict[str, Any]]:
        """`seed` starts the sequence of random scenarios. `options["scenario_seed"]` picks one."""
        super().reset(seed=seed)
        if options and "scenario_seed" in options:
            scenario_seed = int(options["scenario_seed"])
        else:
            scenario_seed = int(
                self.np_random.integers(self._scenarios.start, self._scenarios.stop)
            )
        task = make_task(self._stage, scenario_seed, self._generator, self._config.hold)
        self._episode = Episode(task, scenario_seed, self._config.afterburner, *self._rewards)
        return self._episode.observe().vector(), {"scenario_seed": scenario_seed}

    def step(
        self, action: ActionVector
    ) -> tuple[ObservationVector, SupportsFloat, bool, bool, dict[str, Any]]:
        episode = self._episode
        if episode is None or episode.end_reason is not None:
            raise RuntimeError("Call reset() before step()")
        height, turn, speed = (float(value) for value in np.clip(action, -1, 1))
        chosen: Action = (height, turn, speed)
        parts = episode.fly(to_target(chosen, episode.state, self._limits), chosen)

        reason = episode.end_reason
        # The time limit is not the pilot's doing, so it is "truncated" and not "terminated".
        terminated = reason in FAILURES or reason == "all_finished"
        truncated = reason == "time_limit"
        info: dict[str, Any] = {"parts": parts}
        if reason is not None:
            info["summary"] = episode.summary()
        return episode.observe().vector(), sum(parts.values()), terminated, truncated, info


def make_env(stage: str, reward: WaypointReward, scenarios: range) -> FlightEnv:
    """A plain function, because Windows has to send it to new processes."""
    return FlightEnv(stage, reward, scenarios)

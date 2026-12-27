"""Loads a trained policy file. This is the only way a model gets into a flight.

Model files can run code when they are loaded, so only open files that this project made.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO

from aircraft.pilots.model import Network
from aircraft.rl.observation import OBSERVATION_SIZE, Action, ObservationVector


@lru_cache(maxsize=4)  # an evaluation flies the same model many times
def load_network(policy_file: Path) -> Network:
    torch.set_num_threads(1)  # one tiny network: more threads only get in each other's way
    model = PPO.load(policy_file, device="cpu")
    if model.observation_space.shape != (OBSERVATION_SIZE,):
        raise ValueError(f"{policy_file} was trained with other inputs, so it cannot fly here")

    def network(observation: ObservationVector) -> Action:
        # "Deterministic" means the network's best guess, without the random tries of training.
        action, _ = model.predict(observation, deterministic=True)
        height, turn, speed = (float(value) for value in np.clip(action, -1, 1))
        return height, turn, speed

    return network

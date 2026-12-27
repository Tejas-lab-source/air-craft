"""Turns a target into stick, rudder and throttle, 120 times a second.

It works in two layers. The outer layer turns "where to be" into "how to move": a heading error
becomes a bank angle, a height error becomes a climb rate. The inner layer moves the controls
until the aircraft really has that bank, climb rate and speed.

It sees only its target and the aircraft's own state, never radar, waypoints or other aircraft.
"""

import json
import math
from dataclasses import dataclass, fields
from operator import attrgetter
from pathlib import Path

from aircraft.simulation.geo import shortest_turn
from aircraft.simulation.jsbsim_engine import DEFAULT_DT_S, AircraftState, Controls

CONFIG_VERSION = 1
DEFAULT_CONFIG = Path(__file__).parents[3] / "config" / "controller.f16.json"


@dataclass(frozen=True, slots=True)
class Target:
    """Fly to this height, heading and speed."""

    alt_m: float
    heading_deg: float
    speed_mps: float


@dataclass(frozen=True, slots=True)
class AssistTarget:
    """Hold this bank and climb rate. For a human flying with assistance."""

    bank_deg: float
    climb_mps: float
    speed_mps: float


@dataclass(frozen=True, slots=True)
class ControllerConfig:
    """Gains and limits. The values and their meaning are in docs/flight_controller.md."""

    khdg: float
    bank_max_deg: float
    bank_rate_dps: float
    protect_start_aoa_deg: float
    protect_full_aoa_deg: float
    protect_bank_deg: float
    kr: float
    kir: float
    kp: float
    roll_i_limit: float
    kalt: float
    climb_max_mps: float
    climb_accel_mps2: float
    kvs: float
    kivs: float
    kq: float
    pitch_i_limit: float
    turn_pull: float
    turn_pull_bank_max_deg: float
    elevator_max: float
    kv: float
    kiv: float
    throttle_max: float
    kbeta: float
    dry_throttle_max: float
    dry_slow_start_mps: float
    dry_slow_full_mps: float
    alt_min_m: float
    alt_max_m: float
    speed_min_mps: float
    speed_max_mps: float


@dataclass(frozen=True, slots=True)
class ControlOutput:
    """The controls, and the names of the limits that changed what was asked for."""

    controls: Controls
    limits: tuple[str, ...]


def load_config(path: Path = DEFAULT_CONFIG) -> ControllerConfig:
    """Read a controller file. Every value must be there, and nothing else."""
    values = json.loads(path.read_text(encoding="utf-8"))
    version = values.pop("version", None)
    if version != CONFIG_VERSION:
        raise ValueError(f"{path.name}: version must be {CONFIG_VERSION}, got {version}")
    expected = {field.name for field in fields(ControllerConfig)}
    if values.keys() != expected:
        raise ValueError(
            f"{path.name}: missing {sorted(expected - values.keys())}, "
            f"unknown {sorted(values.keys() - expected)}"
        )
    for name, value in values.items():
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f"{path.name}: {name} must be a number of at least 0, got {value!r}")
    return ControllerConfig(**values)


_TARGET_VALUES = attrgetter(*(field.name for field in fields(Target)))
_ASSIST_VALUES = attrgetter(*(field.name for field in fields(AssistTarget)))


class FlightController:
    """One controller per aircraft: it remembers its commands and integrators between steps."""

    def __init__(
        self,
        config: ControllerConfig,
        trim_throttle: float,
        afterburner: bool = True,
        dt: float = DEFAULT_DT_S,
    ) -> None:
        self.afterburner = afterburner
        """May be switched at any time during a flight."""
        self._config = config
        self._trim_throttle = trim_throttle
        self._dt = dt
        self._bank_cmd = 0.0
        self._climb_cmd = 0.0
        self._roll_i = 0.0
        self._pitch_i = 0.0
        self._speed_i = 0.0
        self._limits: list[str] = []

    def step(self, target: Target | AssistTarget, state: AircraftState) -> ControlOutput:
        """Work out the controls for the next time step."""
        values = _TARGET_VALUES if isinstance(target, Target) else _ASSIST_VALUES
        if not all(map(math.isfinite, values(target))):
            raise ValueError(f"Target values must be finite numbers, got {target}")
        cfg = self._config
        self._limits = []

        speed = self._limit("target_speed", target.speed_mps, cfg.speed_min_mps, cfg.speed_max_mps)
        speed_error = speed - state.speed_mps
        if isinstance(target, Target):
            alt = self._limit("target_altitude", target.alt_m, cfg.alt_min_m, cfg.alt_max_m)
            bank = cfg.khdg * shortest_turn(state.heading_deg, target.heading_deg)
            climb = cfg.kalt * (alt - state.alt_m)
        else:
            bank = target.bank_deg
            climb = target.climb_mps

        bank = self._limit("bank", bank, -cfg.bank_max_deg, cfg.bank_max_deg)
        safe_bank = self._safe_bank(state.aoa_deg)
        bank = self._limit("bank_to_keep_height", bank, -safe_bank, safe_bank)
        climb = self._limit("climb_rate", climb, -cfg.climb_max_mps, cfg.climb_max_mps)
        if not self.afterburner:
            climb = self._limit(
                "climb_to_keep_speed", climb, -math.inf, self._dry_climb(speed_error)
            )

        # Move the commands gradually, so a new target never jerks the aircraft.
        self._bank_cmd = self._approach(
            "bank_rate", self._bank_cmd, bank, cfg.bank_rate_dps * self._dt
        )
        self._climb_cmd = self._approach(
            "climb_acceleration", self._climb_cmd, climb, cfg.climb_accel_mps2 * self._dt
        )

        controls = Controls(
            aileron=self._aileron(state),
            elevator=self._elevator(state),
            rudder=self._limit("rudder", -cfg.kbeta * state.sideslip_deg, -1, 1),
            throttle=self._throttle(speed_error),
        )
        return ControlOutput(controls, tuple(self._limits))

    def _aileron(self, state: AircraftState) -> float:
        cfg = self._config
        error = self._bank_cmd - state.roll_deg
        wanted = cfg.kr * error + self._roll_i - cfg.kp * state.roll_rate_rps
        aileron = self._limit("aileron", wanted, -1, 1)
        if not _pushes_further(error, wanted, aileron):
            grown = self._roll_i + cfg.kir * error * self._dt
            self._roll_i = _clamp(grown, -cfg.roll_i_limit, cfg.roll_i_limit)
        return aileron

    def _elevator(self, state: AircraftState) -> float:
        """Works in "pull" (positive = nose up) and flips the sign for JSBSim at the end."""
        cfg = self._config
        error = self._climb_cmd - state.climb_mps
        # A banked wing lifts partly sideways, so a turn needs extra pull to hold height.
        bank = math.radians(min(abs(state.roll_deg), cfg.turn_pull_bank_max_deg))
        turn_pull = cfg.turn_pull * (1 / math.cos(bank) - 1)
        wanted = cfg.kvs * error + self._pitch_i + turn_pull - cfg.kq * state.pitch_rate_rps
        pull = self._limit("elevator", wanted, -cfg.elevator_max, 1)
        if not _pushes_further(error, wanted, pull):
            grown = self._pitch_i + cfg.kivs * error * self._dt
            self._pitch_i = _clamp(grown, -cfg.pitch_i_limit, cfg.pitch_i_limit)
        return -pull

    def _throttle(self, speed_error: float) -> float:
        cfg = self._config
        highest = cfg.throttle_max if self.afterburner else cfg.dry_throttle_max
        wanted = self._trim_throttle + cfg.kv * speed_error + self._speed_i
        throttle = self._limit("throttle", wanted, 0, highest)
        if not _pushes_further(speed_error, wanted, throttle):
            self._speed_i += cfg.kiv * speed_error * self._dt
        # Also handles the afterburner being switched off while the integrator is high.
        self._speed_i = _clamp(self._speed_i, -self._trim_throttle, highest - self._trim_throttle)
        return throttle

    def _safe_bank(self, aoa_deg: float) -> float:
        """Most bank the wing can carry. A high angle of attack means little lift is left.

        The change must stay gradual: a steep one makes the bank swing to and fro.
        """
        cfg = self._config
        aoa_range = cfg.protect_full_aoa_deg - cfg.protect_start_aoa_deg
        share = _clamp((cfg.protect_full_aoa_deg - aoa_deg) / aoa_range, 0, 1)
        return cfg.protect_bank_deg + share * (cfg.bank_max_deg - cfg.protect_bank_deg)

    def _dry_climb(self, speed_error: float) -> float:
        """Highest climb rate without afterburner: full while speed holds, 0 when far too slow."""
        cfg = self._config
        slow_range = cfg.dry_slow_full_mps - cfg.dry_slow_start_mps
        share = _clamp((cfg.dry_slow_full_mps - speed_error) / slow_range, 0, 1)
        return cfg.climb_max_mps * share

    def _limit(self, name: str, value: float, low: float, high: float) -> float:
        limited = _clamp(value, low, high)
        if limited != value:
            self._limits.append(name)
        return limited

    def _approach(self, name: str, current: float, wanted: float, max_change: float) -> float:
        return current + self._limit(name, wanted - current, -max_change, max_change)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _pushes_further(error: float, wanted: float, limited: float) -> bool:
    """True when the output is already at its limit and the error asks for even more."""
    return (wanted - limited) * error > 0

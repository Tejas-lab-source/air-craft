"""What a learning pilot controls, version 1: three numbers from -1 to 1 (section 13.3)."""

from aircraft.control.flight_controller import ControllerConfig, Target
from aircraft.rl.observation import Action
from aircraft.simulation.geo import shortest_turn, wrap_360
from aircraft.simulation.jsbsim_engine import AircraftState

ACTION_VERSION = 1
ACTION_SIZE = 3

ALT_CHANGE_M = 1000
HEADING_CHANGE_DEG = 30
SPEED_CHANGE_MPS = 50


def to_target(action: Action, own: AircraftState, limits: ControllerConfig) -> Target:
    """Changes to the current state, kept inside the envelope."""
    height, turn, speed = (_unit(value) for value in action)
    return Target(
        alt_m=_clamp(own.alt_m + ALT_CHANGE_M * height, limits.alt_min_m, limits.alt_max_m),
        heading_deg=wrap_360(own.heading_deg + HEADING_CHANGE_DEG * turn),
        speed_mps=_clamp(
            own.speed_mps + SPEED_CHANGE_MPS * speed, limits.speed_min_mps, limits.speed_max_mps
        ),
    )


def to_action(target: Target, own: AircraftState) -> Action:
    """The action that comes closest to a target. Far targets are cut to the largest change."""
    return (
        _unit((target.alt_m - own.alt_m) / ALT_CHANGE_M),
        _unit(shortest_turn(own.heading_deg, target.heading_deg) / HEADING_CHANGE_DEG),
        _unit((target.speed_mps - own.speed_mps) / SPEED_CHANGE_MPS),
    )


def _unit(value: float) -> float:
    return _clamp(float(value), -1.0, 1.0)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))

"""One training flight: the normal simulation, judged by the reward after every decision.

Everything that is scored goes through this class, whoever flies: the learning network, the rules
pilot or random actions. So their scores can be compared.
"""

from collections import Counter
from dataclasses import dataclass, replace

from aircraft.contracts.recording import EndReason
from aircraft.control.flight_controller import Target
from aircraft.pilots.base import Observation
from aircraft.rl.observation import Action
from aircraft.rl.reward import (
    HoldFlown,
    HoldReward,
    Parts,
    WaypointFlown,
    WaypointReward,
    hold_reward,
    roughness,
    waypoint_reward,
)
from aircraft.rl.tasks import Task
from aircraft.simulation.geo import shortest_turn
from aircraft.simulation.jsbsim_engine import DEFAULT_DT_S, AircraftState
from aircraft.simulation.runner import DECISION_STEPS, Simulation

FAILURES: tuple[EndReason, ...] = (
    "crashed",
    "collision",
    "left_map",
    "fuel_empty",
    "simulation_error",
)
DECISION_S = DECISION_STEPS * DEFAULT_DT_S
NO_ACTION: Action = (0.0, 0.0, 0.0)

# The gate of stage 1 (PROJECT.md section 15.2). Not in a config file: a gate is not for tuning.
GATE_LAST_DECISIONS = 300  # 30 s
GATE_ALT_M, GATE_HEADING_DEG, GATE_SPEED_MPS = 50, 3, 5


@dataclass(frozen=True, slots=True)
class Summary:
    """One finished episode, as plain values that can travel between processes."""

    seed: int
    reason: EndReason
    reward: float
    honest_reward: float
    """The reward with the fuel that the thrust needs. From reward version 3 on, both are equal."""
    parts: Parts
    decisions: int
    time_s: float
    fuel_used_kg: float
    fuel_needed_kg: float
    """What the thrust would cost in a real engine. More than fuel_used_kg when the pilot pumps
    the throttle, which JSBSim rewards by mistake. See docs/measurements.md."""
    waypoints_reached: int
    waypoints_total: int
    on_target: float
    """Hold task: share of the last 30 s inside the gate limits. A failed flight gets 0."""
    limit_decisions: int
    """Decisions with more than 9 g or 25 degrees angle of attack."""
    roughness: float
    """Mean squared change of the actions from one decision to the next: 0 is perfectly smooth."""
    throttle_travel: float
    """How far the throttle moves in one second, added up. Flicker makes this large."""
    speed_mps: float
    speed_climbing_mps: float | None
    """Mean speed while climbing faster than 10 m/s. None when it never did."""
    speed_descending_mps: float | None
    closest_distance_m: float | None
    """To the other jet. None when only one jet flies."""

    @property
    def failed(self) -> bool:
        return self.reason in FAILURES


class _RemotePilot:
    """Passes on whatever target was set from outside."""

    target: Target

    def reset(self, seed: int) -> None:
        """Nothing to forget."""

    def decide(self, observation: Observation) -> Target:
        return self.target


class Episode:
    def __init__(
        self,
        task: Task,
        seed: int,
        afterburner: bool,
        waypoint_config: WaypointReward,
        hold_config: HoldReward,
    ) -> None:
        self._task = task
        self._seed = seed
        self._waypoint_config = waypoint_config
        self._hold_config = hold_config
        self._pilot = _RemotePilot()
        self._simulation = Simulation(
            task.scenario, {"A": self._pilot}, seed, afterburner, task.hold
        )
        self._previous_action = NO_ACTION
        self._totals: Counter[str] = Counter()
        self._on_target: list[bool] = []
        self._decisions = 0
        self._limit_decisions = 0
        self._roughness = 0.0
        self._throttle_travel = 0.0
        self._fuel_needed_kg = 0.0
        self._speeds: list[tuple[float, float]] = []  # speed and climb rate

    @property
    def state(self) -> AircraftState:
        return self._simulation.state("A")

    @property
    def end_reason(self) -> EndReason | None:
        return self._simulation.end_reason

    def observe(self) -> Observation:
        return replace(self._simulation.observation("A"), previous_action=self._previous_action)

    def fly(self, target: Target, action: Action) -> Parts:
        """Fly one decision (0.1 s) and return its points. `action` is only used for scoring."""
        simulation, referee = self._simulation, self._simulation.referee
        waypoint = referee.next_waypoint("A")
        before = self.state
        self._pilot.target = target
        exceeded = too_close = False
        needed_before = self._fuel_needed_kg
        for _ in range(DECISION_STEPS):
            simulation.step()
            self._fuel_needed_kg += self.state.fuel_needed_kgps * DEFAULT_DT_S
            exceeded = exceeded or referee.is_true_now("A", "limit_exceeded")
            too_close = too_close or referee.are_too_close
            if simulation.end_reason is not None:
                break
        after = self.state
        failed = simulation.end_reason in FAILURES

        hold = self._task.hold
        if hold is None:
            # Always measured to the old goal. The jump to the next waypoint is no progress.
            parts = waypoint_reward(
                WaypointFlown(
                    action=action,
                    previous_action=self._previous_action,
                    limit_exceeded=exceeded,
                    failed=failed,
                    progress_m=referee.distance_to_waypoint_m("A", waypoint, before)
                    - referee.distance_to_waypoint_m("A", waypoint, after),
                    fuel_kg=before.fuel_kg - after.fuel_kg,
                    fuel_needed_kg=self._fuel_needed_kg - needed_before,
                    waypoints_reached=referee.next_waypoint("A") - waypoint,
                    too_close=too_close,
                ),
                self._waypoint_config,
            )
        else:
            errors = (
                after.alt_m - hold.alt_m,
                shortest_turn(hold.heading_deg, after.heading_deg),
                after.speed_mps - hold.speed_mps,
            )
            limits = (GATE_ALT_M, GATE_HEADING_DEG, GATE_SPEED_MPS)
            self._on_target.append(
                all(abs(error) <= limit for error, limit in zip(errors, limits, strict=True))
            )
            parts = hold_reward(
                HoldFlown(action, self._previous_action, exceeded, failed, *errors),
                self._hold_config,
            )
        self._roughness += roughness(action, self._previous_action)
        self._limit_decisions += exceeded
        self._throttle_travel += abs(after.throttle - before.throttle)
        self._speeds.append((after.speed_mps, after.climb_mps))
        self._previous_action = action
        self._totals.update(parts)
        self._decisions += 1
        return parts

    def summary(self) -> Summary:
        """Only after the episode has ended."""
        result = self._simulation.result
        (jet,) = result.aircraft
        last = self._on_target[-GATE_LAST_DECISIONS:]
        failed = result.reason in FAILURES
        reward = float(sum(self._totals.values()))
        honest: float = reward
        if "fuel" in self._totals:
            needed_points = self._waypoint_config.fuel_per_kg * self._fuel_needed_kg
            honest += needed_points - self._totals["fuel"]
        return Summary(
            seed=self._seed,
            reason=result.reason,
            reward=reward,
            honest_reward=honest,
            parts=dict(self._totals),
            decisions=self._decisions,
            time_s=jet.time_s,
            fuel_used_kg=jet.fuel_used_kg,
            fuel_needed_kg=self._fuel_needed_kg,
            waypoints_reached=jet.waypoints_reached,
            waypoints_total=jet.waypoints_total,
            on_target=sum(last) / len(last) if last and not failed else 0.0,
            limit_decisions=self._limit_decisions,
            roughness=self._roughness / self._decisions,
            throttle_travel=self._throttle_travel / (self._decisions * DECISION_S),
            speed_mps=_mean([speed for speed, _ in self._speeds]) or 0.0,
            speed_climbing_mps=_mean([speed for speed, climb in self._speeds if climb > 10]),
            speed_descending_mps=_mean([speed for speed, climb in self._speeds if climb < -10]),
            closest_distance_m=result.closest_distance_m,
        )


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None

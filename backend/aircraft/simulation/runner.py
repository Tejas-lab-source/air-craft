"""The simulation loop (PROJECT.md section 4). Every run uses this one loop."""

from collections.abc import Iterator, Mapping
from dataclasses import replace

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event
from aircraft.contracts.recording import EndReason, RunResult
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import AircraftSnapshot, Snapshot, Surfaces, TargetView
from aircraft.control.flight_controller import AssistTarget, FlightController, Target, load_config
from aircraft.pilots.base import Decision, Observation, Pilot
from aircraft.pilots.human import HumanPilot
from aircraft.sensors.errors import load_sensor_config
from aircraft.sensors.suite import Sensors
from aircraft.simulation.events import Referee, load_event_config
from aircraft.simulation.geo import wrap_360
from aircraft.simulation.jsbsim_engine import (
    AFTERBURNER_THROTTLE,
    AircraftState,
    Controls,
    EngineError,
)
from aircraft.simulation.world import World

DECISION_STEPS = 12  # 10 decisions a second
SNAPSHOT_STEPS = 4  # 30 snapshots a second
WAITING_TURN_DEG = 10  # keeps the heading target this far ahead: a gentle 30 degree bank


class Simulation:
    """One run from start to end. It never waits, so it runs as fast as the computer allows."""

    def __init__(
        self,
        scenario: Scenario,
        pilots: Mapping[AircraftId, Pilot],
        seed: int,
        afterburner: bool = True,
        hold: Target | None = None,
        snapshot_steps: int = SNAPSHOT_STEPS,
    ) -> None:
        """With `hold`, the task is to hold that target instead of flying the courses."""
        self._snapshot_steps = snapshot_steps
        self._afterburner = afterburner
        self._scenario = scenario
        self._world = World(scenario)
        if pilots.keys() != self._world.states.keys():
            raise ValueError(
                f"Pilots are needed for exactly {sorted(self._world.states)}, got {sorted(pilots)}"
            )
        self._pilots = pilots
        self._sensors = Sensors(scenario, seed, load_sensor_config())
        self._referee = Referee(scenario, self._world.states, load_event_config(), hold)
        config = load_config()
        self._controllers = {
            aircraft_id: FlightController(config, throttle, afterburner)
            for aircraft_id, throttle in self._world.trim_throttles.items()
        }
        self._decisions: dict[AircraftId, Decision] = {}
        self._decided_at = -1  # the step of the last decision, so nobody is asked twice
        self._waiting_alt_m: dict[AircraftId, float] = {}
        for pilot in pilots.values():
            pilot.reset(seed)
        self._sensors.update(0, self._world.states)

    @property
    def result(self) -> RunResult:
        """Only available after the run has ended."""
        return self._referee.result()

    @property
    def end_reason(self) -> EndReason | None:
        """None while the run goes on."""
        return self._referee.end_reason

    @property
    def referee(self) -> Referee:
        """For code that judges a flight, such as the reward. Never for a pilot."""
        return self._referee

    def state(self, aircraft_id: AircraftId) -> AircraftState:
        """The true state of one jet. Its own pilot may know it, the other pilot may not."""
        return self._world.states[aircraft_id]

    def observation(self, aircraft_id: AircraftId) -> Observation:
        """What the pilot of this jet may know now."""
        state = self._world.states[aircraft_id]
        return Observation(
            own=state,
            goal=self._referee.goal(aircraft_id, state),
            tracks=self._sensors.tracks(aircraft_id),
            area=self._scenario.map,
        )

    def messages(self) -> Iterator[Snapshot | Event]:
        """Fly the whole run, giving snapshots and events in time order."""
        yield self.first_snapshot()
        while self.end_reason is None:
            yield from self.advance()

    def first_snapshot(self) -> Snapshot:
        self._decide()  # so that it can already show the targets
        return self._snapshot()

    def advance(self) -> list[Snapshot | Event]:
        """One physics step, with everything it has to tell."""
        events = self.step()
        failed = self.end_reason == "simulation_error"  # then there is no new state to show
        due = self._world.steps % self._snapshot_steps == 0 or self.end_reason is not None
        return [self._snapshot(), *events] if due and not failed else list(events)

    def stop(self) -> list[Snapshot | Event]:
        """Somebody asked to end the run before its natural end."""
        return [self._snapshot(), self._referee.stop("stopped")]

    def step(self) -> list[Event]:
        """One physics step. Pilots are asked first when a decision is due."""
        world = self._world
        if world.steps % DECISION_STEPS == 0 and self._decided_at != world.steps:
            self._decide()
        self._ask_humans()
        states = world.states
        controls = {}
        for aircraft_id, decision in self._decisions.items():
            if isinstance(decision, Controls):
                limit = 1.0 if self._afterburner else AFTERBURNER_THROTTLE
                controls[aircraft_id] = replace(decision, throttle=min(decision.throttle, limit))
            else:
                controller = self._controllers[aircraft_id]
                controls[aircraft_id] = controller.step(decision, states[aircraft_id]).controls
        try:
            states = world.step(controls)
        except EngineError:
            return [self._referee.stop("simulation_error")]
        self._sensors.update(world.steps, states)
        return self._referee.check(world.steps, states, self._sensors.has_contacts())

    def _decide(self) -> None:
        self._decided_at = self._world.steps
        for aircraft_id, state in self._world.states.items():
            if self._referee.has_finished(aircraft_id):
                self._decisions[aircraft_id] = self._wait(aircraft_id, state)
            else:
                observation = self.observation(aircraft_id)
                self._decisions[aircraft_id] = self._pilots[aircraft_id].decide(observation)

    def _ask_humans(self) -> None:
        """At every step, because a tenth of a second would already feel slow."""
        for aircraft_id, pilot in self._pilots.items():
            if isinstance(pilot, HumanPilot) and not self._referee.has_finished(aircraft_id):
                self._decisions[aircraft_id] = pilot.decide(self.observation(aircraft_id))

    def _wait(self, aircraft_id: AircraftId, state: AircraftState) -> Target:
        """A finished jet circles near its last waypoint until the other one is done.

        It stays in the world, so the other jet can still see it and must still keep clear.
        """
        speed = self._referee.start_speed_mps(aircraft_id)
        alt_m = self._waiting_alt_m.setdefault(aircraft_id, state.alt_m)
        return Target(alt_m, wrap_360(state.heading_deg + WAITING_TURN_DEG), speed)

    def _snapshot(self) -> Snapshot:
        return Snapshot(
            type="state",
            version=1,
            seq=-(-self._world.steps // self._snapshot_steps),
            sim_time_s=self._world.sim_time_s,
            aircraft=tuple(
                self._aircraft_snapshot(aircraft_id, state)
                for aircraft_id, state in self._world.states.items()
            ),
        )

    def _aircraft_snapshot(self, aircraft_id: AircraftId, state: AircraftState) -> AircraftSnapshot:
        """Rounded, because more digits only make recordings larger."""
        target = _shown_target(self._decisions[aircraft_id], state)
        pilot = self._pilots[aircraft_id]
        return AircraftSnapshot(
            id=aircraft_id,
            lat=round(state.lat, 7),
            lon=round(state.lon, 7),
            alt_m=round(state.alt_m, 2),
            heading_deg=round(state.heading_deg, 3),
            pitch_deg=round(state.pitch_deg, 3),
            roll_deg=round(state.roll_deg, 3),
            speed_mps=round(state.speed_mps, 3),
            climb_mps=round(state.climb_mps, 3),
            g=round(state.g, 3),
            aoa_deg=round(state.aoa_deg, 3),
            sideslip_deg=round(state.sideslip_deg, 3),
            throttle=round(state.throttle, 4),
            afterburner=state.afterburner,
            fuel_kg=round(state.fuel_kg, 3),
            fuel_flow_kgps=round(state.fuel_flow_kgps, 4),
            mass_kg=round(state.mass_kg, 2),
            target=TargetView(
                alt_m=round(target.alt_m, 2),
                heading_deg=round(wrap_360(target.heading_deg), 3),
                speed_mps=round(target.speed_mps, 3),
            ),
            waypoint=self._referee.next_waypoint(aircraft_id),
            contacts=self._sensors.tracks(aircraft_id).contacts,
            surfaces=Surfaces(
                aileron_deg=round(state.aileron_deg, 2),
                elevator_deg=round(state.elevator_deg, 2),
                rudder_deg=round(state.rudder_deg, 2),
            ),
            input_seq=pilot.applied_seq if isinstance(pilot, HumanPilot) else None,
        )


def _shown_target(decision: Decision, state: AircraftState) -> Target:
    """A human who flies by hand has no target height or heading, so the present ones are shown."""
    if isinstance(decision, Target):
        return decision
    speed = decision.speed_mps if isinstance(decision, AssistTarget) else state.speed_mps
    return Target(state.alt_m, state.heading_deg, max(0.0, speed))

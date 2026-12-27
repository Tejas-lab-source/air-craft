"""The simulation loop (PROJECT.md section 4). Every run uses this one loop."""

from collections.abc import Iterator, Mapping

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event
from aircraft.contracts.recording import EndReason, RunResult
from aircraft.contracts.scenario import Scenario
from aircraft.contracts.snapshot import AircraftSnapshot, Snapshot, TargetView
from aircraft.control.flight_controller import FlightController, Target, load_config
from aircraft.pilots.base import Observation, Pilot
from aircraft.sensors.errors import load_sensor_config
from aircraft.sensors.suite import Sensors
from aircraft.simulation.events import Referee, load_event_config
from aircraft.simulation.geo import wrap_360
from aircraft.simulation.jsbsim_engine import AircraftState, EngineError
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
    ) -> None:
        """With `hold`, the task is to hold that target instead of flying the courses."""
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
        self._targets: dict[AircraftId, Target] = {}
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
        self._decide()  # so that the first snapshot can already show the targets
        yield self._snapshot()
        while self.end_reason is None:
            events = self.step()
            failed = self.end_reason == "simulation_error"  # then there is no new state to show
            if not failed and (
                self._world.steps % SNAPSHOT_STEPS == 0 or self.end_reason is not None
            ):
                yield self._snapshot()
            yield from events

    def step(self) -> list[Event]:
        """One physics step. Pilots are asked first when a decision is due."""
        world = self._world
        if world.steps % DECISION_STEPS == 0 and self._decided_at != world.steps:
            self._decide()
        states = world.states
        controls = {
            aircraft_id: controller.step(self._targets[aircraft_id], states[aircraft_id]).controls
            for aircraft_id, controller in self._controllers.items()
        }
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
                self._targets[aircraft_id] = self._wait(aircraft_id, state)
            else:
                observation = self.observation(aircraft_id)
                self._targets[aircraft_id] = self._pilots[aircraft_id].decide(observation)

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
            seq=-(-self._world.steps // SNAPSHOT_STEPS),
            sim_time_s=self._world.sim_time_s,
            aircraft=tuple(
                self._aircraft_snapshot(aircraft_id, state)
                for aircraft_id, state in self._world.states.items()
            ),
        )

    def _aircraft_snapshot(self, aircraft_id: AircraftId, state: AircraftState) -> AircraftSnapshot:
        """Rounded, because more digits only make recordings larger."""
        target = self._targets[aircraft_id]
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
        )

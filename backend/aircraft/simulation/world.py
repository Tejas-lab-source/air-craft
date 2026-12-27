"""The true state of one run: every aircraft and carrier, on one clock."""

from collections.abc import Mapping

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Carrier, Environment, Scenario, ScenarioAircraft
from aircraft.simulation.jsbsim_engine import (
    DEFAULT_DT_S,
    AircraftEngine,
    AircraftState,
    Controls,
    StartState,
    Wind,
)


def start_engine(aircraft: ScenarioAircraft, environment: Environment) -> AircraftEngine:
    """Start one aircraft of a scenario. Raises EngineError if it cannot fly level there."""
    start = aircraft.start
    return AircraftEngine(
        aircraft.model,
        StartState(start.lat, start.lon, start.alt_m, start.heading_deg, start.speed_mps),
        aircraft.fuel_kg,
        wind=Wind(environment.wind_mps, environment.wind_from_deg),
    )


class World:
    """Moves all aircraft together. It decides nothing: the controls come from outside."""

    def __init__(self, scenario: Scenario) -> None:
        self.carriers: tuple[Carrier, ...] = scenario.carriers
        """They stay where the scenario puts them."""
        self._engines = {
            aircraft.id: start_engine(aircraft, scenario.environment)
            for aircraft in scenario.aircraft
        }
        self._steps = 0

    @property
    def steps(self) -> int:
        """Time steps since the start. Sensors count in steps, so rounding never shifts them."""
        return self._steps

    @property
    def sim_time_s(self) -> float:
        return self._steps * DEFAULT_DT_S

    @property
    def states(self) -> dict[AircraftId, AircraftState]:
        """The latest state of every aircraft, by id."""
        return {aircraft_id: engine.state for aircraft_id, engine in self._engines.items()}

    @property
    def trim_throttles(self) -> dict[AircraftId, float]:
        """The throttle each aircraft's Flight Controller starts from."""
        return {aircraft_id: engine.trim_throttle for aircraft_id, engine in self._engines.items()}

    def step(self, controls: Mapping[AircraftId, Controls]) -> dict[AircraftId, AircraftState]:
        """Advance every aircraft by the same time step."""
        if controls.keys() != self._engines.keys():
            raise ValueError(
                f"Controls are needed for exactly {sorted(self._engines)}, got {sorted(controls)}"
            )
        for aircraft_id, engine in self._engines.items():
            engine.step(controls[aircraft_id])
        self._steps += 1
        return self.states

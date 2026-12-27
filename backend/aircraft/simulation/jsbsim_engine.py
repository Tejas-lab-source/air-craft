"""One F-16 flown by JSBSim, seen from outside in metric units.

This is the only file that knows JSBSim property names, feet or pounds (golden rule 8).
"""

import math
from dataclasses import dataclass, fields
from operator import attrgetter

import jsbsim

from aircraft.simulation.geo import wrap_360
from aircraft.simulation.units import (
    feet_to_metres,
    kg_to_pounds,
    metres_to_feet,
    pounds_force_to_newtons,
    pounds_to_kg,
)

DEFAULT_DT_S = 1 / 120
MAX_FUEL_KG = 3162.0  # the two main tanks; JSBSim would silently drop anything above this
IDLE_FUEL_PPS = 0.21046  # pounds per second; what this engine burns with the throttle closed
ENGINE_AVERAGE_S = 10.0  # longer than any throttle pumping, shorter than a climb
AFTERBURNER_THROTTLE = 0.5  # above this throttle command the afterburner burns


class EngineError(RuntimeError):
    """JSBSim could not start or could not continue a flight."""


@dataclass(frozen=True, slots=True)
class StartState:
    """Where and how a flight begins. Speed is through the air, not over the ground."""

    lat: float
    lon: float
    alt_m: float
    heading_deg: float
    speed_mps: float


@dataclass(frozen=True, slots=True)
class Wind:
    """Steady wind, the same everywhere. As in weather reports, the direction is where it blows
    from: a wind from 270 (west) pushes the aircraft east."""

    speed_mps: float = 0.0
    from_deg: float = 0.0


CALM = Wind()


@dataclass(frozen=True, slots=True)
class Controls:
    """Pilot controls with JSBSim's signs. All zero except throttle means "stay trimmed".

    aileron:  -1 to 1, positive rolls right
    elevator: -1 to 1, NEGATIVE pulls the nose up. It is added to the trim setting, and the
              model limits the sum to -1 to +0.44
    rudder:   -1 to 1, the opposite sign to sideslip reduces sideslip
    throttle: 0 to 1, above 0.5 is afterburner
    """

    aileron: float
    elevator: float
    rudder: float
    throttle: float

    def __post_init__(self) -> None:
        # Written so that NaN also fails: every comparison with NaN is false.
        for name in ("aileron", "elevator", "rudder"):
            value = getattr(self, name)
            if not -1 <= value <= 1:
                raise ValueError(f"{name} must be between -1 and 1, got {value}")
        if not 0 <= self.throttle <= 1:
            raise ValueError(f"throttle must be between 0 and 1, got {self.throttle}")


@dataclass(frozen=True, slots=True)
class AircraftState:
    """Everything the rest of the project may know about the aircraft at one moment."""

    sim_time_s: float
    lat: float
    lon: float
    alt_m: float
    heading_deg: float
    pitch_deg: float
    roll_deg: float
    roll_rate_rps: float
    pitch_rate_rps: float
    yaw_rate_rps: float
    speed_mps: float
    """Through the air. With wind, the speed over the ground is different."""
    ground_speed_mps: float
    climb_mps: float
    g: float
    aoa_deg: float
    sideslip_deg: float
    throttle: float
    afterburner: bool
    fuel_kg: float
    fuel_flow_kgps: float
    fuel_needed_kgps: float
    """What the thrust of the last seconds costs in an engine that is run steadily. JSBSim's own
    flow is lower when the throttle is pumped, unlike a real engine. See docs/fuel_loophole.md."""
    mass_kg: float
    thrust_n: float
    aileron_deg: float
    """Where the surfaces are now. Positive rolls right, raises the nose, turns the nose right."""
    elevator_deg: float
    rudder_deg: float


# All values of a state at once. This runs 120 times a second, and `astuple` is ten times slower.
_START_VALUES = attrgetter(*(field.name for field in fields(StartState)))
_STATE_VALUES = attrgetter(*(field.name for field in fields(AircraftState)))


class AircraftEngine:
    """Owns one JSBSim instance, trimmed for level flight and ready to step."""

    def __init__(
        self,
        model: str,
        start: StartState,
        fuel_kg: float,
        dt: float = DEFAULT_DT_S,
        wind: Wind = CALM,
    ) -> None:
        if model != "f16":
            raise ValueError(f"Unknown aircraft model {model!r}: only 'f16' is supported")
        if not all(map(math.isfinite, _START_VALUES(start))):
            raise ValueError(f"Start values must be finite numbers, got {start}")
        if not (math.isfinite(wind.from_deg) and 0 <= wind.speed_mps < math.inf):
            raise ValueError(f"Wind must be a finite direction and a speed from 0, got {wind}")
        if not 0 < fuel_kg <= MAX_FUEL_KG:
            raise ValueError(
                f"Fuel must be more than 0 and at most {MAX_FUEL_KG:.0f} kg, got {fuel_kg}"
            )
        if not (math.isfinite(dt) and dt > 0):
            raise ValueError(f"dt must be more than 0 seconds, got {dt}")

        self._dt = dt
        self._steps = 0
        self._fdm = _start_jsbsim(model, start, fuel_kg, dt, wind)
        self.trim_throttle: float = self._fdm["fcs/throttle-cmd-norm"]
        """Throttle that holds the start speed in level flight."""
        self._mean_thrust = self._mean_tsfc = 0.0
        self._update_engine_averages(share=1.0)  # the trimmed engine is the starting point
        self._state = self._read_state()

    @property
    def state(self) -> AircraftState:
        """The latest valid state. After a failed step it is the one before the failure."""
        return self._state

    def step(self, controls: Controls) -> AircraftState:
        """Apply the controls and advance by one time step."""
        fdm = self._fdm
        fdm["fcs/aileron-cmd-norm"] = controls.aileron
        fdm["fcs/elevator-cmd-norm"] = controls.elevator
        fdm["fcs/rudder-cmd-norm"] = controls.rudder
        fdm["fcs/throttle-cmd-norm"] = controls.throttle

        if not fdm.run():
            raise EngineError(f"JSBSim stopped after {self._state.sim_time_s:.2f} s")
        self._steps += 1
        self._update_engine_averages(share=self._dt / ENGINE_AVERAGE_S)
        state = self._read_state()
        if not all(map(math.isfinite, _STATE_VALUES(state))):
            raise EngineError(f"JSBSim gave a non-finite value at {state.sim_time_s:.2f} s")
        self._state = state
        return state

    def _update_engine_averages(self, share: float) -> None:
        """Move the averages of thrust and fuel use per thrust a little towards the values now."""
        fdm = self._fdm
        name = "atsfc" if fdm["fcs/throttle-cmd-norm"] > AFTERBURNER_THROTTLE else "tsfc"
        self._mean_thrust += share * (fdm["propulsion/engine/thrust-lbs"] - self._mean_thrust)
        self._mean_tsfc += share * (fdm[f"propulsion/engine/{name}"] - self._mean_tsfc)

    def _fuel_needed_pps(self) -> float:
        """Average thrust times average fuel use per pound of thrust and hour, but at least idle.

        The averages matter. This engine is more efficient at high power, so moment by moment,
        short bursts would look cheaper than steady thrust. No real engine can use that.
        """
        return max(IDLE_FUEL_PPS, self._mean_thrust * self._mean_tsfc / 3600)

    def _read_state(self) -> AircraftState:
        fdm = self._fdm
        throttle = fdm["fcs/throttle-cmd-norm"]
        fuel_kg = pounds_to_kg(fdm["propulsion/total-fuel-lbs"])
        has_fuel = fuel_kg > 0
        # With empty tanks JSBSim keeps reporting the last flow, although nothing burns.
        flow_pps = fdm["propulsion/engine/fuel-flow-rate-pps"] if has_fuel else 0.0
        burner = has_fuel and throttle > AFTERBURNER_THROTTLE
        return AircraftState(
            sim_time_s=self._steps * self._dt,  # from the step count, so it never drifts
            lat=fdm["position/lat-geod-deg"],
            lon=fdm["position/long-gc-deg"],
            alt_m=feet_to_metres(fdm["position/h-sl-ft"]),
            heading_deg=wrap_360(fdm["attitude/psi-deg"]),
            pitch_deg=fdm["attitude/theta-deg"],
            roll_deg=fdm["attitude/phi-deg"],
            roll_rate_rps=fdm["velocities/p-rad_sec"],
            pitch_rate_rps=fdm["velocities/q-rad_sec"],
            yaw_rate_rps=fdm["velocities/r-rad_sec"],
            speed_mps=feet_to_metres(fdm["velocities/vt-fps"]),
            ground_speed_mps=feet_to_metres(fdm["velocities/vg-fps"]),
            climb_mps=feet_to_metres(fdm["velocities/h-dot-fps"]),
            # About +1 in level flight. The similar n-pilot-z-norm has the opposite sign.
            g=fdm["accelerations/Nz"],
            aoa_deg=fdm["aero/alpha-deg"],
            sideslip_deg=fdm["aero/beta-deg"],
            throttle=throttle,
            afterburner=burner,
            fuel_kg=fuel_kg,
            fuel_flow_kgps=pounds_to_kg(flow_pps),
            fuel_needed_kgps=pounds_to_kg(self._fuel_needed_pps()) if has_fuel else 0.0,
            mass_kg=pounds_to_kg(fdm["inertia/weight-lbs"]),
            thrust_n=pounds_force_to_newtons(fdm["propulsion/engine/thrust-lbs"]),
            aileron_deg=fdm["fcs/left-aileron-pos-deg"],  # the right one is always opposite
            elevator_deg=-fdm["fcs/elevator-pos-deg"],
            rudder_deg=-fdm["fcs/rudder-pos-deg"],
        )


def _start_jsbsim(
    model: str, start: StartState, fuel_kg: float, dt: float, wind: Wind
) -> jsbsim.FGFDMExec:
    """Create and trim a JSBSim aircraft. The order of these steps matters."""
    # Stops the banner that FGFDMExec prints when created. JSBSim gives this class no type hints.
    jsbsim.FGJSBBase().debug_lvl = 0  # type: ignore[no-untyped-call]
    fdm = jsbsim.FGFDMExec(None)
    fdm.set_debug_level(0)
    if not fdm.load_model(model):
        raise EngineError(f"JSBSim could not load the aircraft model {model!r}")
    fdm.set_dt(dt)

    fdm["ic/h-sl-ft"] = metres_to_feet(start.alt_m)
    fdm["ic/lat-geod-deg"] = start.lat
    fdm["ic/long-gc-deg"] = start.lon
    _set_heading_speed_and_wind(fdm, start, wind)
    fdm["gear/gear-cmd-norm"] = 0
    fdm["gear/gear-pos-norm"] = 0
    for tank in (0, 1):
        fdm[f"propulsion/tank[{tank}]/contents-lbs"] = kg_to_pounds(fuel_kg) / 2

    if not fdm.run_ic():
        raise EngineError(f"JSBSim rejected the start conditions: {start}, fuel {fuel_kg} kg")
    fdm["propulsion/set-running"] = -1  # -1 means all engines
    try:
        fdm["simulation/do_simple_trim"] = 0  # 0 means full trim in the air
    except jsbsim.TrimFailureError as error:
        raise EngineError(
            f"JSBSim finds no level flight from these start conditions: {start}, fuel {fuel_kg} kg"
        ) from error
    return fdm


def _set_heading_speed_and_wind(fdm: jsbsim.FGFDMExec, start: StartState, wind: Wind) -> None:
    """Start with the wanted airspeed along the nose, already drifting with the wind.

    JSBSim changes one of these values when another is set, so the order matters. Setting the
    airspeed directly gives a wrong airspeed or a sideways start as soon as there is wind.
    """
    fdm["ic/psi-true-deg"] = start.heading_deg
    # The speed must come first: JSBSim ignores a direction while the wind speed is 0.
    fdm["ic/vw-mag-fps"] = metres_to_feet(wind.speed_mps)
    fdm["ic/vw-dir-deg"] = wrap_360(wind.from_deg + 180)  # JSBSim wants where it blows to

    heading, wind_from = math.radians(start.heading_deg), math.radians(wind.from_deg)
    north_mps = start.speed_mps * math.cos(heading) - wind.speed_mps * math.cos(wind_from)
    east_mps = start.speed_mps * math.sin(heading) - wind.speed_mps * math.sin(wind_from)
    fdm["ic/vn-fps"] = metres_to_feet(north_mps)
    fdm["ic/ve-fps"] = metres_to_feet(east_mps)
    fdm["ic/psi-true-deg"] = start.heading_deg  # setting the velocity turned the nose

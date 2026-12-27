"""All sensors of one run. This is the only place where the true world becomes contacts."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from aircraft.contracts.base import AircraftId
from aircraft.contracts.scenario import Carrier, Radar, Scenario
from aircraft.contracts.snapshot import Contact
from aircraft.sensors.carrier import carrier_linked, carrier_sees
from aircraft.sensors.errors import Sensor, SensorConfig, SensorQuality, Track
from aircraft.sensors.radar import own_radar_sees
from aircraft.simulation.jsbsim_engine import AircraftState

SeesTarget = Callable[[AircraftState, AircraftState], bool]


@dataclass(frozen=True, slots=True)
class Tracks:
    """Everything one jet knows about the other. The two sources are never mixed."""

    own: Track | None
    carrier: Track | None

    @property
    def contacts(self) -> tuple[Contact, ...]:
        return tuple(track.contact for track in (self.own, self.carrier) if track is not None)


@dataclass(frozen=True, slots=True)
class _JetSensors:
    own: tuple[Sensor, SeesTarget]
    carrier: tuple[Sensor, SeesTarget] | None


class Sensors:
    """Call `update` once for every world step, beginning with step 0."""

    def __init__(self, scenario: Scenario, seed: int, config: SensorConfig) -> None:
        self._step = 0
        self._jets: dict[AircraftId, _JetSensors] = {}
        for aircraft in scenario.aircraft:
            # The name of the stream belongs to this sensor alone, so sensors never share numbers.
            stream = f"{seed}/{aircraft.id}"
            carriers = [c for c in scenario.carriers if c.supports == aircraft.id]
            self._jets[aircraft.id] = _JetSensors(
                own=_own_sensor(aircraft.radar, config, f"{stream}/own"),
                carrier=_carrier_sensor(carriers[0], config, f"{stream}/carrier")
                if carriers
                else None,
            )

    def update(self, step: int, states: Mapping[AircraftId, AircraftState]) -> None:
        self._step = step
        for aircraft_id, jet in self._jets.items():
            own = states[aircraft_id]
            # A world holds at most two jets, so there is at most one other.
            target = next((s for other, s in states.items() if other != aircraft_id), None)
            for sensor, sees in (jet.own, *([jet.carrier] if jet.carrier else [])):
                if sensor.is_due(step):
                    visible = target is not None and sees(own, target)
                    sensor.measure(step, own, target if visible else None)
                sensor.deliver(step)

    def has_contacts(self) -> dict[AircraftId, tuple[bool, bool]]:
        """For every jet: does it have an own-radar contact, and a carrier contact?"""
        return {
            aircraft_id: (
                jet.own[0].has_contact,
                jet.carrier is not None and jet.carrier[0].has_contact,
            )
            for aircraft_id, jet in self._jets.items()
        }

    def tracks(self, aircraft_id: AircraftId) -> Tracks:
        """What this jet knows now."""
        jet = self._jets[aircraft_id]
        return Tracks(
            own=jet.own[0].track(self._step),
            carrier=jet.carrier[0].track(self._step) if jet.carrier else None,
        )


def _own_sensor(radar: Radar, config: SensorConfig, stream: str) -> tuple[Sensor, SeesTarget]:
    quality, range_km, miss_chance = config.own, radar.range_km, 0.0
    if radar.jammed:
        jamming = config.jamming
        range_km *= jamming.range_factor
        miss_chance = jamming.miss_chance
        quality = SensorQuality(
            update_every_s=quality.update_every_s,
            delay_s=quality.delay_s,
            error_m=quality.error_m * jamming.error_factor,
        )

    def sees(own: AircraftState, target: AircraftState) -> bool:
        return own_radar_sees(own, target, range_km, radar.fov_deg)

    return Sensor("own", quality, miss_chance, config.drop_after_s, stream), sees


def _carrier_sensor(
    carrier: Carrier, config: SensorConfig, stream: str
) -> tuple[Sensor, SeesTarget]:
    def sees(own: AircraftState, target: AircraftState) -> bool:
        return carrier_linked(carrier, own) and carrier_sees(carrier, target)

    return Sensor("carrier", config.carrier, 0.0, config.drop_after_s, stream), sees

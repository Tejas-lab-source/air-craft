"""Can a carrier see the target and tell the jet that it supports? This is god mode."""

from aircraft.contracts.scenario import Carrier
from aircraft.simulation.geo import LatLon, distance_m
from aircraft.simulation.jsbsim_engine import AircraftState


def carrier_sees(carrier: Carrier, target: AircraftState) -> bool:
    """True when the target is inside the coverage circle. No limit when radar_km is None."""
    return _within(carrier, target, carrier.radar_km)


def carrier_linked(carrier: Carrier, supported: AircraftState) -> bool:
    """True when the supported jet can receive data. No limit when datalink_km is None."""
    return _within(carrier, supported, carrier.datalink_km)


def _within(carrier: Carrier, aircraft: AircraftState, limit_km: float | None) -> bool:
    """Measured along the surface, so the limit is exactly the circle drawn on the map."""
    if limit_km is None:
        return True
    distance = distance_m(LatLon(carrier.lat, carrier.lon), LatLon(aircraft.lat, aircraft.lon))
    return distance <= limit_km * 1000

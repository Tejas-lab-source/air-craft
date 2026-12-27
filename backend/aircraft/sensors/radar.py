"""Can a jet's own radar see the target at this moment?"""

import math

from aircraft.simulation.geo import LatLon, bearing_deg, distance_m
from aircraft.simulation.jsbsim_engine import AircraftState


def own_radar_sees(
    own: AircraftState, target: AircraftState, range_km: float, fov_deg: float
) -> bool:
    """True when the target is in range and inside the cone around the nose.

    Both are measured in 3D, so a target far above the nose can be outside the cone.
    """
    here, there = LatLon(own.lat, own.lon), LatLon(target.lat, target.lon)
    surface_m = distance_m(here, there)
    height_m = target.alt_m - own.alt_m
    if math.hypot(surface_m, height_m) > range_km * 1000:
        return False
    if surface_m == 0 and height_m == 0:
        return True

    # Angle between the nose and the line to the target.
    turn = math.radians(bearing_deg(here, there) - own.heading_deg)
    up = math.atan2(height_m, surface_m)
    nose_up = math.radians(own.pitch_deg)
    cosine = math.cos(up) * math.cos(nose_up) * math.cos(turn) + math.sin(up) * math.sin(nose_up)
    off_nose_deg = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
    return off_nose_deg <= fov_deg / 2

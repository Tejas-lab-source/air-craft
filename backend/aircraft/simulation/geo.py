"""Distance, bearing and local metres on the WGS84 Earth.

JSBSim reports geodetic latitude on the WGS84 ellipsoid, so we measure on the same shape.
A round Earth would be wrong by up to about 0.5%, which is hundreds of metres across our map.

The formulas are Vincenty's (1975), accurate to under a millimetre. All distances are along
the surface at sea level; height is handled separately.
"""

import math
from typing import NamedTuple

EQUATOR_RADIUS_M = 6378137.0
FLATTENING = 1 / 298.257223563
POLE_RADIUS_M = EQUATOR_RADIUS_M * (1 - FLATTENING)

_MAX_ITERATIONS = 100
_TOLERANCE_RAD = 1e-12  # about 0.006 mm on the ground


class LatLon(NamedTuple):
    lat: float
    lon: float


class LocalPosition(NamedTuple):
    """Metres east and north of a chosen origin."""

    east_m: float
    north_m: float


def wrap_360(angle_deg: float) -> float:
    """Bring any angle into 0 <= angle < 360."""
    wrapped = angle_deg % 360.0
    # A tiny negative angle rounds up to exactly 360.0, which must read as 0.
    return 0.0 if wrapped == 360.0 else wrapped


def shortest_turn(from_deg: float, to_deg: float) -> float:
    """Degrees to turn between two headings the short way: positive = right, -180 to 180."""
    return wrap_360(to_deg - from_deg + 180) - 180


def distance_m(start: LatLon, end: LatLon) -> float:
    """Shortest distance along the surface."""
    return _inverse(start, end)[0]


def bearing_deg(start: LatLon, end: LatLon) -> float:
    """Direction to leave `start` in to reach `end`: 0 = north, 90 = east.

    The bearing changes slightly along the way, because the shortest path is a curve on a map.
    Between two identical points it is 0.
    """
    return _inverse(start, end)[1]


def destination(start: LatLon, bearing: float, distance: float) -> LatLon:
    """The point reached by travelling `distance` metres from `start` on a first bearing."""
    azimuth = math.radians(bearing)
    sin_az, cos_az = math.sin(azimuth), math.cos(azimuth)

    tan_u1 = (1 - FLATTENING) * math.tan(math.radians(start.lat))
    cos_u1 = 1 / math.hypot(1, tan_u1)
    sin_u1 = tan_u1 * cos_u1

    sigma1 = math.atan2(tan_u1, cos_az)
    sin_alpha = cos_u1 * sin_az
    cos_sq_alpha = 1 - sin_alpha**2
    a, b = _series(cos_sq_alpha)

    first_guess = distance / (POLE_RADIUS_M * a)
    sigma = first_guess
    for _ in range(_MAX_ITERATIONS):
        cos_2sm = math.cos(2 * sigma1 + sigma)
        previous = sigma
        sigma = first_guess + _delta_sigma(b, math.sin(sigma), math.cos(sigma), cos_2sm)
        if abs(sigma - previous) < _TOLERANCE_RAD:
            break

    sin_s, cos_s = math.sin(sigma), math.cos(sigma)
    cos_2sm = math.cos(2 * sigma1 + sigma)
    lat = math.atan2(
        sin_u1 * cos_s + cos_u1 * sin_s * cos_az,
        (1 - FLATTENING) * math.hypot(sin_alpha, sin_u1 * sin_s - cos_u1 * cos_s * cos_az),
    )
    lam = math.atan2(sin_s * sin_az, cos_u1 * cos_s - sin_u1 * sin_s * cos_az)
    lon_change = lam - _longitude_correction(sin_alpha, cos_sq_alpha, sigma, sin_s, cos_s, cos_2sm)
    lon = wrap_360(start.lon + math.degrees(lon_change) + 180) - 180
    return LatLon(math.degrees(lat), lon)


def to_local(origin: LatLon, point: LatLon) -> LocalPosition:
    """Convert a position to metres east and north of `origin`.

    Distance and direction from the origin are exact. Distances between two points that are both
    far from the origin are slightly stretched, so use `distance_m` for those.
    """
    distance, bearing = _inverse(origin, point)
    angle = math.radians(bearing)
    return LocalPosition(distance * math.sin(angle), distance * math.cos(angle))


def from_local(origin: LatLon, position: LocalPosition) -> LatLon:
    """The reverse of `to_local`."""
    bearing = math.degrees(math.atan2(position.east_m, position.north_m))
    return destination(origin, bearing, math.hypot(position.east_m, position.north_m))


def _inverse(start: LatLon, end: LatLon) -> tuple[float, float]:
    """Distance in metres and first bearing in degrees between two points."""
    if start == end:
        return 0.0, 0.0

    u1 = math.atan((1 - FLATTENING) * math.tan(math.radians(start.lat)))
    u2 = math.atan((1 - FLATTENING) * math.tan(math.radians(end.lat)))
    sin_u1, cos_u1 = math.sin(u1), math.cos(u1)
    sin_u2, cos_u2 = math.sin(u2), math.cos(u2)
    lon_change = math.radians(wrap_360(end.lon - start.lon + 180) - 180)

    lam = lon_change
    for _ in range(_MAX_ITERATIONS):
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        east = cos_u2 * sin_lam
        north = cos_u1 * sin_u2 - sin_u1 * cos_u2 * cos_lam
        sin_s = math.hypot(east, north)
        cos_s = sin_u1 * sin_u2 + cos_u1 * cos_u2 * cos_lam
        if sin_s == 0:
            return 0.0, 0.0  # same place written differently, such as longitude 180 and -180
        sigma = math.atan2(sin_s, cos_s)
        sin_alpha = cos_u1 * cos_u2 * sin_lam / sin_s
        cos_sq_alpha = 1 - sin_alpha**2
        # On the equator cos_sq_alpha is 0 and this term has no effect.
        cos_2sm = cos_s - 2 * sin_u1 * sin_u2 / cos_sq_alpha if cos_sq_alpha > 0 else 0.0
        previous = lam
        lam = lon_change + _longitude_correction(
            sin_alpha, cos_sq_alpha, sigma, sin_s, cos_s, cos_2sm
        )
        if abs(lam - previous) < _TOLERANCE_RAD:
            a, b = _series(cos_sq_alpha)
            distance = POLE_RADIUS_M * a * (sigma - _delta_sigma(b, sin_s, cos_s, cos_2sm))
            return distance, wrap_360(math.degrees(math.atan2(east, north)))

    raise ValueError(f"No distance found between {start} and {end}: they are on opposite sides")


def _series(cos_sq_alpha: float) -> tuple[float, float]:
    """Vincenty's A and B: how much the ellipsoid stretches this particular path."""
    u_sq = cos_sq_alpha * (EQUATOR_RADIUS_M**2 - POLE_RADIUS_M**2) / POLE_RADIUS_M**2
    a = 1 + u_sq / 16384 * (4096 + u_sq * (-768 + u_sq * (320 - 175 * u_sq)))
    b = u_sq / 1024 * (256 + u_sq * (-128 + u_sq * (74 - 47 * u_sq)))
    return a, b


def _delta_sigma(b: float, sin_s: float, cos_s: float, cos_2sm: float) -> float:
    inner = cos_s * (2 * cos_2sm**2 - 1)
    inner -= b / 6 * cos_2sm * (4 * sin_s**2 - 3) * (4 * cos_2sm**2 - 3)
    return b * sin_s * (cos_2sm + b / 4 * inner)


def _longitude_correction(
    sin_alpha: float,
    cos_sq_alpha: float,
    sigma: float,
    sin_s: float,
    cos_s: float,
    cos_2sm: float,
) -> float:
    """Difference between longitude on the ellipsoid and on Vincenty's helper sphere."""
    f = FLATTENING
    c = f / 16 * cos_sq_alpha * (4 + f * (4 - 3 * cos_sq_alpha))
    inner = cos_2sm + c * cos_s * (2 * cos_2sm**2 - 1)
    return (1 - c) * f * sin_alpha * (sigma + c * sin_s * inner)

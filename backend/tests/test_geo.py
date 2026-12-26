"""Geography against reference values.

Unless noted, the expected numbers come from GeographicLib 2, a separate and more precise
implementation. It was run once by hand and is not a dependency.
"""

import pytest

from aircraft.simulation.geo import (
    LatLon,
    LocalPosition,
    bearing_deg,
    destination,
    distance_m,
    from_local,
    shortest_turn,
    to_local,
    wrap_360,
)

MAP_CENTRE = LatLon(15.0, 88.0)


@pytest.mark.parametrize(
    ("start", "end", "distance", "bearing"),
    [
        # One degree along the equator and one degree north from it.
        (LatLon(0, 0), LatLon(0, 1), 111319.4908, 90.0),
        (LatLon(0, 0), LatLon(1, 0), 110574.3886, 0.0),
        # Flinders Peak to Buninyong, the classic published test line.
        (
            LatLon(-37.9510334166667, 144.424867888889),
            LatLon(-37.6528211388889, 143.926495527778),
            54972.2711,
            306.868159,
        ),
        # First leg of the preset course, and the carrier to jet A's last waypoint.
        (LatLon(14.6, 87.2), LatLon(14.6, 87.6), 43099.1184, 89.949586),
        (LatLon(14.2, 86.8), LatLon(14.7, 89.2), 264614.4821, 77.634784),
        # Across the line where longitude jumps from 180 to -180.
        (LatLon(10, 179.5), LatLon(10.5, -179.5), 122722.0960, 63.126374),
    ],
)
def test_distance_and_bearing(start: LatLon, end: LatLon, distance: float, bearing: float) -> None:
    assert distance_m(start, end) == pytest.approx(distance, abs=0.001)
    assert distance_m(end, start) == pytest.approx(distance, abs=0.001)
    assert bearing_deg(start, end) == pytest.approx(bearing, abs=1e-5)


def test_same_point() -> None:
    assert distance_m(MAP_CENTRE, MAP_CENTRE) == 0
    assert bearing_deg(MAP_CENTRE, MAP_CENTRE) == 0
    assert distance_m(LatLon(10, 180), LatLon(10, -180)) == pytest.approx(0, abs=1e-6)


def test_opposite_sides_of_the_earth_is_a_clear_error() -> None:
    with pytest.raises(ValueError, match="opposite sides"):
        distance_m(LatLon(0, 0), LatLon(0.5, 179.7))


def test_destination() -> None:
    point = destination(MAP_CENTRE, 45, 200_000)
    assert point.lat == pytest.approx(16.27411338, abs=1e-7)
    assert point.lon == pytest.approx(89.32298939, abs=1e-7)


def test_destination_crosses_the_date_line() -> None:
    assert destination(LatLon(0, 179.5), 90, 111319.4908).lon == pytest.approx(-179.5)


def test_local_directions() -> None:
    assert to_local(MAP_CENTRE, MAP_CENTRE) == (0, 0)
    north = to_local(MAP_CENTRE, LatLon(15.1, 88.0))
    assert north.north_m > 11_000
    assert north.east_m == pytest.approx(0, abs=1e-6)
    west = to_local(MAP_CENTRE, LatLon(15.0, 87.9))
    assert west.east_m < -10_000


@pytest.mark.parametrize("east", [-200_000.0, 0.0, 200_000.0])
@pytest.mark.parametrize("north", [-150_000.0, 0.0, 150_000.0])
def test_local_round_trip_over_the_whole_map(east: float, north: float) -> None:
    point = from_local(MAP_CENTRE, LocalPosition(east, north))
    back = to_local(MAP_CENTRE, point)
    assert back.east_m == pytest.approx(east, abs=0.001)
    assert back.north_m == pytest.approx(north, abs=0.001)


@pytest.mark.parametrize(
    ("angle", "expected"), [(0, 0), (360, 0), (-90, 270), (725, 5), (-1e-17, 0)]
)
def test_wrap_360(angle: float, expected: float) -> None:
    assert wrap_360(angle) == expected


@pytest.mark.parametrize(
    ("start", "end", "turn"),
    [(350, 10, 20), (10, 350, -20), (90, 180, 90), (0, 270, -90), (5, 725, 0)],
)
def test_shortest_turn(start: float, end: float, turn: float) -> None:
    assert shortest_turn(start, end) == turn

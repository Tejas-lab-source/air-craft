"""Conversions against published values."""

import pytest

from aircraft.simulation import units


def test_known_values() -> None:
    assert units.feet_to_metres(1000) == pytest.approx(304.8)
    assert units.metres_to_feet(7000) == pytest.approx(22965.8793)
    assert units.pounds_to_kg(6972) == pytest.approx(3162.446, abs=0.001)
    assert units.kg_to_pounds(3000) == pytest.approx(6613.8679)
    assert units.pounds_force_to_newtons(1) == pytest.approx(4.4482216)


def test_there_and_back() -> None:
    assert units.metres_to_feet(units.feet_to_metres(123.4)) == pytest.approx(123.4)
    assert units.kg_to_pounds(units.pounds_to_kg(123.4)) == pytest.approx(123.4)

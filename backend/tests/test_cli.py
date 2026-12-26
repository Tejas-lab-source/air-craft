"""The fly command."""

import pytest

from aircraft.cli import main


def test_fly_prints_a_level_flight_with_fuel(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fly", "--seconds", "60"]) == 0
    lines = capsys.readouterr().out.splitlines()
    rows = [line.split() for line in lines if line[:6].strip().replace(".", "").isdigit()]
    assert [row[0] for row in rows] == ["0.0", "10.0", "20.0", "30.0", "40.0", "50.0", "60.0"]
    assert {row[1] for row in rows} == {"7000.0"}
    fuel = [float(row[5]) for row in rows]
    assert fuel == sorted(fuel, reverse=True)
    assert fuel[0] == 3000.0
    assert fuel[-1] == pytest.approx(3000 - 0.31 * 60, abs=0.5)


def test_impossible_flight_is_a_clear_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fly", "--speed-mps", "80"]) == 1
    assert "cannot fly level" in capsys.readouterr().err


@pytest.mark.parametrize("seconds", ["0", "-5", "nan", "abc"])
def test_bad_seconds_are_rejected(seconds: str) -> None:
    with pytest.raises(SystemExit):
        main(["fly", "--seconds", seconds])

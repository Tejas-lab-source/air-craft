"""The command line."""

from pathlib import Path

import pytest

from aircraft import cli
from aircraft.cli import main
from aircraft.control.step_tests import StepTest


def test_fly_prints_a_level_flight_with_fuel(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fly", "--seconds", "60"]) == 0
    lines = capsys.readouterr().out.splitlines()
    rows = [line.split() for line in lines if line[:6].strip().replace(".", "").isdigit()]
    assert [row[0] for row in rows] == ["0.0", "10.0", "20.0", "30.0", "40.0", "50.0", "60.0"]
    assert {row[1] for row in rows} == {"7000.0"}
    fuel = [float(row[7]) for row in rows]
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


def test_fly_to_a_target(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fly", "--to-alt-m", "8000", "--to-heading-deg", "120"]) == 0
    last_row = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("  60.0"))
    assert float(last_row.split()[1]) == pytest.approx(8000, abs=20)
    assert float(last_row.split()[2]) == pytest.approx(120, abs=1)


def test_step_tests_print_results_and_save_plots(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    short = (StepTest("one", "One", alt_change_m=100, seconds=5), StepTest("two", "Two", seconds=5))
    monkeypatch.setattr(cli, "STEP_TESTS", short)
    assert main(["step-tests", "--out", str(tmp_path / "plots")]) == 0
    output = capsys.readouterr().out
    assert "never" in output  # 100 m cannot be climbed in 5 s, and the table must say so
    images = sorted((tmp_path / "plots").iterdir())
    assert [image.name for image in images] == ["one.png", "two.png"]
    assert all(image.read_bytes().startswith(b"\x89PNG") for image in images)

"""The command line."""

from pathlib import Path

import pytest

from aircraft import cli
from aircraft.cli import main
from aircraft.control.step_tests import StepTest
from aircraft.scenarios.loader import PRESET_FOLDER, PRESET_IDS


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
    assert "no level flight" in capsys.readouterr().err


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


def test_validate_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    preset = (PRESET_FOLDER / "preset_4.json").read_text(encoding="utf-8")
    path = tmp_path / "mine.json"

    path.write_text(preset, encoding="utf-8")
    assert main(["validate", str(path)]) == 0
    assert "mine.json: valid" in capsys.readouterr().out

    path.write_text(preset.replace('"radar_km": 150', '"radar_km": 500'), encoding="utf-8")
    assert main(["validate", str(path)]) == 0
    assert "Warning: carriers[0].radar_km:" in capsys.readouterr().out

    path.write_text(preset.replace('"fuel_kg": 3000', '"fuel_kg": 5000'), encoding="utf-8")
    assert main(["validate", str(path)]) == 1
    output = capsys.readouterr().out
    assert "NOT VALID" in output
    assert "Error: aircraft[0].fuel_kg: Fuel must be more than 0 and at most 3162 kg" in output
    assert "Error: aircraft[1].fuel_kg:" in output


def test_validate_a_missing_file(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "nowhere.json"]) == 1
    assert "nowhere.json" in capsys.readouterr().err


@pytest.mark.parametrize("preset_id", PRESET_IDS)
def test_run_every_preset(preset_id: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", preset_id, "--seconds", "10"]) == 0
    rows = [line.split() for line in capsys.readouterr().out.splitlines() if line[:2] in "A B "]
    ends = {row[0]: row for row in rows if row[1:2] == ["10.0"]}
    assert sorted(ends) == ["A", "B"]
    for row, heading in ((ends["A"], 90), (ends["B"], 270)):
        assert float(row[4]) == pytest.approx(7000, abs=1)
        assert float(row[5]) == pytest.approx(heading, abs=0.2)
        assert float(row[6]) == pytest.approx(250, abs=0.5)
        assert float(row[9]) == pytest.approx(2.5, abs=0.01)


def test_sense_prints_sources_and_the_reason(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sense", "preset_2", "--seconds", "10", "--every", "5"]) == 0
    output = capsys.readouterr().out
    assert "0.0 s  C1: B is inside coverage" in output
    assert "0.5 s  A carrier: contact found" in output
    assert "No jet detected" not in output
    (row,) = [line for line in output.splitlines() if line.startswith("    10  ")]
    assert row.split()[1] == "-"  # own radar of A sees nothing, its carrier does
    assert "km" in row

    assert main(["sense", "preset_1", "--seconds", "2"]) == 0
    assert "No jet detected the other" in capsys.readouterr().out

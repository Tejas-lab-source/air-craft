"""The command line."""

from pathlib import Path

import pytest

from aircraft import cli
from aircraft.cli import main
from aircraft.contracts.evaluation import BaselineReport
from aircraft.control.step_tests import StepTest
from aircraft.recording import reader, recorder
from aircraft.scenarios.loader import PRESET_FOLDER, LoadedScenario, load_preset
from aircraft.storage.files import write_baseline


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


def test_run_and_replay(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    short = load_preset("preset_4")
    scenario = short.scenario.model_copy(update={"time_limit_s": 20.0})
    monkeypatch.setattr(cli, "load_preset", lambda _: LoadedScenario(scenario, ()))
    for module, name in (
        (recorder, "create_recording"),
        (reader, "read_recording_lines"),
        (cli, "recording_map_path"),
    ):
        real = getattr(module, name)
        monkeypatch.setattr(module, name, lambda run_id, *_, real=real: real(run_id, tmp_path))

    assert main(["run", "preset_4", "--a", "rules", "--b", "rules", "--seed", "42"]) == 0
    output = capsys.readouterr().out
    assert "End: time_limit at 20.0 s. Winner: nobody" in output
    assert "replay preset_4_rules_rules_42" in output

    assert main(["replay", "preset_4_rules_rules_42", "--every", "10"]) == 0
    replayed = capsys.readouterr().out
    assert "End: time_limit at 20.0 s. Winner: nobody" in replayed
    rows = [line for line in replayed.splitlines() if line[8:9] in ("A", "B") and line[:6].strip()]
    assert [row[:9].split() for row in rows if row.startswith((" ", "1", "2"))][:2] == [
        ["0.0", "A"],
        ["0.0", "B"],
    ]
    picture = tmp_path / "recordings" / "preset_4_rules_rules_42.png"
    assert picture.read_bytes().startswith(b"\x89PNG")


def test_unknown_pilot_and_missing_recording(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "preset_1", "--a", "ace"]) == 1
    assert "Unknown pilot 'ace'" in capsys.readouterr().err
    assert main(["replay", "does_not_exist"]) == 1
    assert "does_not_exist" in capsys.readouterr().err
    assert main(["replay", "../x"]) == 1
    assert "not a valid ID" in capsys.readouterr().err


def test_baseline_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "write_baseline", lambda text: write_baseline(text, tmp_path))
    assert main(["baseline", "--count", "1", "--processes", "2"]) == 0
    assert "Rules pilot, seeds 1000000 to 1000000" in capsys.readouterr().out
    saved = (tmp_path / "baselines" / "rules_pilot.json").read_text(encoding="utf-8")
    report = BaselineReport.model_validate_json(saved)
    assert [(r.seed, r.afterburner) for r in report.results] == [(1000000, True), (1000000, False)]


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

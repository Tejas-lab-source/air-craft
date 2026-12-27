"""PROJECT.md section 17.3: only `storage/` builds paths of data files."""

import re
from pathlib import Path

import pytest

import aircraft
from aircraft.storage import files

SOURCE = Path(aircraft.__file__).parent

# A folder of data that gets a name added, or a file name that is changed into another one. The
# formatter puts spaces around the /, so a path inside a comment does not count.
BUILDS_A_PATH = re.compile(
    r"""(DATA_FOLDER|_folder\([^()]*\)|\bdata(_folder)?|self\._data|self\._folder)\s/\s[f"'\w]"""
    r"""|\s/\s["']data["']|\.with_(suffix|stem)\(""",
)


def test_no_other_module_builds_a_data_path() -> None:
    found = [
        f"{path.relative_to(SOURCE)}:{number}: {line.strip()}"
        for path in sorted(SOURCE.rglob("*.py"))
        if path.parent.name != "storage"
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if BUILDS_A_PATH.search(line)
    ]
    assert found == []


@pytest.mark.parametrize(
    "line",
    [
        'path = DATA_FOLDER / "hold"',
        'path = job_folder(job_id, data_folder) / "job.json"',
        'path = self._folder / "checkpoints"',
        'path = Path(__file__).parents[2] / "data" / "plots"',
        'path = checkpoint.with_suffix(".pkl")',
    ],
)
def test_the_check_finds_what_it_should_find(line: str) -> None:
    assert BUILDS_A_PATH.search(line)


@pytest.mark.parametrize("name", ["../x", "a/b", "a\\b", "", ".", "x" * 65])
def test_every_path_checks_its_id(name: str, tmp_path: Path) -> None:
    for build in (
        files.job_file,
        files.progress_file,
        files.wish_file,
        files.process_file,
        files.curves_file,
        files.card_file,
        files.model_files,
        files.report_files,
        files.scenario_path,
        files.comparison_path,
        files.recording_path,
        files.recording_map_path,
        files.step_test_plot,
    ):
        with pytest.raises(ValueError, match="not a valid ID"):
            build(name, tmp_path)
    with pytest.raises(ValueError, match="not a valid ID"):
        files.checkpoint_file(name, 1, tmp_path)


def test_a_plot_of_a_pilot_stays_in_its_folder(tmp_path: Path) -> None:
    path = files.hold_plot("model:../../x", 7, tmp_path)
    assert path.parent == tmp_path / "hold"

# Command line

**Code:** `backend/aircraft/cli.py`

Everything works without the page. Run the commands in the `backend` folder with the environment active
(`.venv\Scripts\Activate.ps1` on Windows). `python -m aircraft.cli --help` lists all of them.

| Command, after `python -m aircraft.cli` | What it does |
|---|---|
| `start` | Server and page together, as `start.cmd` does |
| `fly --to-alt-m 8000 --to-heading-deg 120` | Fly one jet to a height and heading |
| `step-tests` | Test the Flight Controller, with a plot of each test in `data/step_tests` |
| `validate ../scenarios/presets/preset_4.json` | Check a scenario file |
| `run preset_4 --a rules --b rules --seed 42` | Fly a race and record it |
| `replay preset_4_rules_rules_42` | Show a recording as a table and a map |
| `sense preset_4` | Show what each jet detects, and from which source |
| `train start hold-1 --stage 1` | Train a network. See [Training](training.md) |
| `hold model:hold-1` | Watch a network hold height, heading and speed |
| `models list` | List the models. See [Evaluation](evaluation.md) |
| `serve`, then `live preset_4` in a second terminal | API server and a test client. See [API server](api.md) |

## Checks

From `backend`:

```
ruff check .
ruff format --check .
mypy
pytest
```

`pytest -m "not slow"` leaves out the longest tests. From `frontend`: `npm run lint`, `npm test`, `npm run build`.

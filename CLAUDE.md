# Working rules for Claude Code

`PROJECT.md` is the single source of truth. Read it fully first, then its
progress log (section 24). The rules for working here are in section 23.

The ones most easily broken:

- Work only on the milestone the owner asked for, then stop.
- Only `backend/aircraft/simulation/jsbsim_engine.py` may know about JSBSim,
  feet or pounds. Everything else uses metres, m/s, kg, seconds and degrees.
- Never invent results. If a VERIFIED value does not match, report both numbers.
  Past differences are listed in `docs/measurements.md`.
- Weapons, targeting and combat tactics are out of scope.
- Explain finished work to the owner in simple English.

## Checks

Run from `backend/`, with the virtual environment active. CI runs the same
commands on Windows and Linux.

```
ruff check .
ruff format --check .
mypy
pytest -m "not slow"
pytest -m slow
python -m aircraft.cli fly --seconds 60
python -m aircraft.cli step-tests
python -m aircraft.cli validate ../scenarios/presets/preset_4.json
python -m aircraft.cli run preset_4 --a rules --b rules --seed 42
python -m aircraft.cli replay preset_4_rules_rules_42
python -m aircraft.cli sense preset_4
python -m aircraft.cli models list
python -m aircraft.cli serve            # then, in a second terminal:
python -m aircraft.cli live preset_4
```

Run from `frontend/`:

```
npm ci
npm run types      # after: python -m aircraft.cli export-schema
npm run lint
npm test
npm run build
```

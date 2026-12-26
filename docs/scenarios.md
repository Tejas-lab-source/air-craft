# Scenarios

**Folders:** `backend/aircraft/scenarios/`, `scenarios/presets/`

**Why:** a scenario is data, not code. One engine flies all of them, and a bad file is refused with a clear reason
before anything starts.

| File | What it does |
|---|---|
| `loader.py` | Reads a file or a preset. Raises `ScenarioError` with every problem |
| `validator.py` | Checks the rules in PROJECT.md sections 8.1 and 11 |
| `generator.py` | Makes a random scenario from a seed, for training |

```python
loaded = load_preset("preset_4")
loaded.scenario.aircraft[0].fuel_kg   # 3000.0
loaded.warnings                       # ()
```

**Example of a problem:** `aircraft[1].fuel_kg: Fuel must be more than 0 and at most 3162 kg`

## Good to know

- **All broken rules are reported together,** except that a file with the wrong shape is refused first.
- **Errors stop a scenario, warnings do not.** A warning says that something is allowed but probably not wanted.
- **Safe range warning:** turns there may move more than 20 m from their height. The table is
  `config/safe_turns.f16.json`, a copy of the one in PROJECT.md section 10. Between two heights, the speed must be
  safe at both. A waypoint has no speed, so its height is checked at the start speed.
- **5 km apart** is measured along the surface, so height difference does not count.
- **Extra checks** that the table does not list: no repeated ids, and no course for an aircraft that does not exist.
- **Presets are read-only.** No code writes to them, and a test checks that they do not change.

## Generator

The ranges are in `config/generator.v1.json`. The same seed always gives the same scenario. Some values are not in
PROJECT.md and are start values: 5 waypoints, up to 1,000 m of climb or descent per leg, and a start within 20 km
east or west and north or south of the map centre, so that every course fits on the map. Each scenario has one jet,
because training stages 1 to 3 fly alone.

**Tests:** `backend/tests/test_scenarios.py` has a passing and a failing case for every rule, all six presets, and 150
generated scenarios.

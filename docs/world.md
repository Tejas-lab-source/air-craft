# World and wind

**Files:** `backend/aircraft/simulation/world.py`, and the wind part of `jsbsim_engine.py`

**Why:** two jets must share one clock, or one could be ahead of the other. The world holds the true state of
everything: both jets, the carriers and the time.

| | |
|---|---|
| **In** | A checked `Scenario`; then the `Controls` of every aircraft for each step |
| **What happens** | Every jet moves 1/120 s, then the clock moves once |
| **Out** | The `AircraftState` of every aircraft, by id |

```python
world = World(load_preset("preset_1").scenario)
states = world.step({"A": controls_a, "B": controls_b})
```

The world decides nothing. Pilots, radar and events come in later milestones. The jets do not touch each other: a
test shows that two jets in one world fly exactly as each does alone.

## Wind

`wind_from_deg` is where the wind comes from, as in weather reports: 270 blows from west to east. It is steady and the
same everywhere.

- `speed_mps` is through the air, and the controller holds that one.
- `ground_speed_mps` is over the sea. Flying east at 250 m/s with 20 m/s of wind from the west gives 270 m/s.

**How it is given to JSBSim.** JSBSim has three traps, found by measuring:

1. Its `ic/vw-dir-deg` is where the wind blows *to*, the opposite of ours.
2. That direction is ignored while the wind speed is 0, so the speed must be set first.
3. Setting the airspeed with `ic/vt-fps` gives a wrong airspeed or a sideways start when there is wind.

So the engine sets heading, wind speed, wind direction, then the speed over the ground north and east
(`ic/vn-fps`, `ic/ve-fps`), and the heading again. In 1,080 combinations of height, speed, fuel, heading and wind up to
60 m/s, every jet started with the right airspeed and heading, and no sideslip. Without wind, flights match the
earlier method to 12 digits.

**Tests:** `backend/tests/test_world.py`. Wind is checked with the distance really flown, not with the speed that JSBSim
reports.

# JSBSim engine

**File:** `backend/aircraft/simulation/jsbsim_engine.py`

**Why:** JSBSim calculates the real flight physics, but has hundreds of properties in feet and
pounds. This module hides it behind one class with metric values.

| | |
|---|---|
| **In** | `StartState` (position, height, heading, speed) and fuel; then `Controls` for each step |
| **What happens** | JSBSim finds the settings for level flight (trim), then moves the jet 1/120 s per step |
| **Out** | `AircraftState`: position, attitude, speed, g, fuel, mass, thrust and more |

```python
engine = AircraftEngine("f16", StartState(14.6, 87.2, 7000, 90, 250), fuel_kg=3000)
state = engine.step(Controls(aileron=0, elevator=0, rudder=0, throttle=engine.trim_throttle))
print(state.alt_m, state.fuel_kg)
```

**Good to know**

- **Negative elevator pulls the nose up.** The elevator is added to the trim setting.
- **Nobody holds the jet level.** With fixed controls it slowly rolls over: after 60 s it was upside
  down and 2,000 m lower. The `fly` command corrects this with a tiny `hold_level` function until
  the Flight Controller arrives in milestone 2.
- **Speed is through the air.** There is no wind yet.
- **Fuel flow is 0 before the first step**, because nothing has burned yet.
- **JSBSim does not report a crash.** It keeps running after the jet hits the sea, so a later
  milestone must check the height itself.
- Impossible starts, bad inputs and non-finite results raise clear errors. After a failed step,
  `engine.state` is still the last valid state.

**Tests:** `backend/tests/test_engine.py` covers start-up, level flight, every control sign, fuel and
mass, exact repeatability, two jets side by side, and errors.

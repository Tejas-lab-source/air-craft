# Flight Controller

**Files:** `backend/aircraft/control/flight_controller.py`, `backend/aircraft/control/step_tests.py`,
`config/controller.f16.json`

**Why:** a pilot, human or AI, should say *where* to fly, not move the stick 120 times a second. The
controller does that part.

| | |
|---|---|
| **In** | `Target` (height, heading, speed) or `AssistTarget` (bank, climb rate, speed), and the `AircraftState` |
| **What happens** | Errors become a wanted bank and climb rate, and those become stick and throttle |
| **Out** | `ControlOutput`: the `Controls`, and the names of the limits that were applied |

```python
controller = FlightController(load_config(), engine.trim_throttle, afterburner=True)
output = controller.step(Target(alt_m=8000, heading_deg=120, speed_mps=250), engine.state)
engine.step(output.controls)
```

## The config file

All gains and limits are in `config/controller.f16.json`. A missing, unknown or negative value is an
error.

| Names | Meaning |
|---|---|
| `khdg`, `bank_max_deg`, `bank_rate_dps` | Bank per degree of heading error, the most bank, how fast it changes |
| `kr`, `kir`, `kp`, `roll_i_limit` | Aileron: error, built-up error, damping, limit on built-up error |
| `kalt`, `climb_max_mps`, `climb_accel_mps2` | Climb rate per metre of height error, the most, how fast it changes |
| `kvs`, `kivs`, `kq`, `pitch_i_limit` | Elevator: error, built-up error, damping, limit on built-up error |
| `turn_pull`, `turn_pull_bank_max_deg` | Extra pull in turns, and the bank where it stops growing |
| `elevator_max` | The most nose-down elevator |
| `kv`, `kiv`, `throttle_max` | Throttle: speed error, built-up error, the most |
| `kbeta` | Rudder per degree of sideslip |
| `dry_throttle_max` | The most throttle with afterburner off |
| `dry_slow_start_mps`, `dry_slow_full_mps` | With afterburner off, climbing is reduced from the first and stops at the second, both in m/s below the target speed |
| `alt_min_m`, `alt_max_m`, `speed_min_mps`, `speed_max_mps` | Targets outside these are moved to the edge |

**Limit names:** `target_altitude`, `target_speed`, `bank`, `climb_rate`, `climb_to_keep_speed`,
`bank_rate`, `climb_acceleration`, `aileron`, `elevator`, `rudder`, `throttle`. Seeing some of them is
normal: every large turn reaches `bank`.

The `limit_exceeded` event (above 9 g or 25 degrees angle of attack) belongs with the other events in
milestone 5. The highest values in the step tests were 3.8 g and 8.6 degrees.

## One gain was changed

Section 10 of PROJECT.md gives `kivs` = 0.02. With that value the jet bobs up and down for ever when it is
heavy, high and slow. The prototype in section 27 does the same, so it is the gain and not the rewrite.

| Climb from 9,000 to 10,000 m, 220 m/s, 3,000 kg of fuel | Climb rate still swinging at the end by |
|---|---|
| Prototype, `kivs` 0.02 | 51 m/s |
| This controller, `kivs` 0.02 | 40 m/s |
| This controller, `kivs` 0.007 | less than 0.1 m/s |

**Cause:** the built-up error grew faster than the jet could respond, so every correction came too late and
overshot. The settling times are almost the same with the new value.

## Step tests

Start: 7,000 m, 250 m/s, 3,000 kg of fuel. Times are until the value stays within 20 m, 1 degree or 2 m/s.

| Change | PROJECT.md | Measured |
|---|---|---|
| Hold level for 150 s | No drift | No drift |
| +1,000 m | 35 s | 35.6 s, no overshoot |
| -1,000 m | 35 s | 35.6 s |
| 90 degree turn | 49 s, within 8 m | Right 49.0 s, 3.0 m. Left 49.8 s, 8.5 m |
| +30 m/s | 10 s | 10.4 s |
| All three together | 53 s, 4 g, 3.3 degrees of sideslip | 53.4 s, 3.8 g, 3.0 degrees |
| 350 to 10, and 10 to 350 | - | 27.7 s and 28.9 s, always the short way |

## Afterburner on and off

Same flight, same time. "Height" is the time to settle at the new height.

| Change | Height, on | Height, off | Fuel, on | Fuel, off |
|---|---|---|---|---|
| 7,000 to 8,000 m, 250 m/s (90 s) | 35.6 s | 35.7 s | 38.4 kg | 34.3 kg |
| 7,000 m, 250 to 280 m/s (90 s) | - (speed 10.4 s) | - (speed 13.1 s) | 51.7 kg | 43.2 kg |
| +1,000 m, +90 degrees, +30 m/s (90 s) | 36.5 s | 55.9 s | 95.0 kg | 51.8 kg |
| 9,000 to 12,000 m, 250 m/s (90 s) | 76.3 s | 82.0 s | 121.1 kg | 44.0 kg |
| 11,000 to 12,000 m, 200 m/s (400 s) | 35.2 s | 64.0 s | 151.6 kg | 119.6 kg |

Below about 9,000 m the jet climbs at the full 50 m/s with little or no afterburner. It costs little time to
leave it off, and saves much fuel in high climbs and when speeding up.

With it off, speed comes first: more than 10 m/s below the target speed, the jet does not climb at all.

## Where it stops working well

The most height lost in a 90 degree turn (the worse of left and right), afterburner allowed:

| 3,000 kg of fuel | 150 m/s | 175 m/s | 200 m/s | 250 m/s | 300 m/s | 350 m/s |
|---|---|---|---|---|---|---|
| 1,000 m | 28 | 13 | 7 | 3 | 4 | 4 |
| 5,000 m | 37 | 26 | 12 | 6 | 5 | 2 |
| 7,000 m | 62 | 29 | 18 | 8 | 9 | 3 |
| 9,000 m | 197 | 44 | 23 | 13 | 16 | 6 |
| 11,000 m | 654 | 134 | 34 | 22 | 27 | 10 |
| 12,000 m | cannot start | 314 | 49 | 27 | 37 | 14 |

- **Good:** 200 m/s or more up to 7,000 m, and 220 m/s or more up to 9,000 m. Height error in turns stays
  under 20 m with any fuel load.
- **Usable:** 10,000 to 12,000 m at 250 m/s or more. Turns lose up to 40 m, then recover.
- **Poor:** below 200 m/s, and worst from 9,000 m up. Slow, thin air cannot carry a 60 degree turn, so the jet sinks,
  by up to 650 m, before it recovers, close to 20 degrees angle of attack. With heavy fuel it can also bob
  by up to 8 m/s. The controller does not reduce the bank to prevent this.
- **The last few degrees of a turn are slow.** Bank shrinks with the heading error, so a 20 degree turn takes
  28 s.
- **No wind** has been tested. There is none until milestone 3.

A 250 m/s left turn at 11,000 m with 3,000 kg loses 21.9 m, just over the 20 m the tests allow. That test is
marked as an expected failure instead of being given a looser limit. Other values of `kivs` do not fix it.

## Tests

`backend/tests/test_flight_controller.py`: the step tests with the limits from section 10 plus 20%, light and
heavy, low and high, afterburner, assisted flying, every limit, and bad input.

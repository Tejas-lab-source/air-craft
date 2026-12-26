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
| `protect_start_aoa_deg`, `protect_full_aoa_deg`, `protect_bank_deg` | Bank protection: the angle of attack where the bank limit starts to shrink, where it stops, and the bank that is always allowed |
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

**Limit names:** `target_altitude`, `target_speed`, `bank`, `bank_to_keep_height`, `climb_rate`,
`climb_to_keep_speed`, `bank_rate`, `climb_acceleration`, `aileron`, `elevator`, `rudder`, `throttle`. Seeing some of them is
normal: every large turn reaches `bank`.

The `limit_exceeded` event (above 9 g or 25 degrees angle of attack) belongs with the other events in
milestone 5. The highest values in the step tests were 3.8 g and 8.6 degrees.

## One gain was changed

The first design in PROJECT.md had `kivs` = 0.02. With that value the jet bobs up and down for ever when it is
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

## Bank protection

A banked wing lifts partly sideways, so a 60 degree turn needs twice the normal lift. In thin air, at low speed
or with much fuel, the wing cannot give that much, and the jet sinks.

**Method:** limit the bank by angle of attack, the best sign of how much lift is left. Up to 9 degrees the full 60
degrees of bank is allowed. From there the limit shrinks evenly, to 20 degrees of bank at 20 degrees angle of
attack. When this happens, `bank_to_keep_height` is in the list of limits.

**Why this method:** it needs one measured value and no tables of height, speed or weight, because all three
already show in the angle of attack. Normal turns stay below 9 degrees, so they do not change at all.

A steeper change was tried and rejected: it made the bank swing by up to 10 degrees. Estimating the bank from
measured g and angle of attack was also tried. It jittered, and did not help at 250 m/s.

90 degree turns at 11,000 m:

| Start | Turn | Height error before | after | Turn time before | after |
|---|---|---|---|---|---|
| 150 m/s, 3,000 kg | Right | 653.9 m | 23.2 m | 46.4 s | 53.0 s |
| 150 m/s, 3,000 kg | Left | 185.7 m | 33.9 m | 39.9 s | 50.1 s |
| 150 m/s, 500 kg | Right | 322.1 m | 25.7 m | 36.8 s | 42.8 s |
| 150 m/s, 500 kg | Left | 124.5 m | 29.0 m | 35.9 s | 40.2 s |
| 250 m/s, 3,000 kg | Right | 15.4 m | 14.1 m | 49.2 s | 49.5 s |
| 250 m/s, 3,000 kg | Left | 21.9 m | 17.9 m | 50.3 s | 51.1 s |
| 250 m/s, 500 kg | Right | 11.3 m | 11.3 m | 48.2 s | 48.2 s |
| 250 m/s, 500 kg | Left | 17.8 m | 17.8 m | 49.3 s | 49.3 s |

At 7,000 m and 250 m/s nothing changes: 49.0 s right and 49.8 s left, before and after.

## Where it stops working well

The largest height error in metres in a 90 degree turn (the worst of left and right, 500 and 3,000 kg):

| Height | 150 m/s | 180 m/s | 200 m/s | 220 m/s | 240 m/s | 280 m/s | 300 m/s | 350 m/s |
|---|---|---|---|---|---|---|---|---|
| 1,000 m | 22 | 12 | 7 | 5 | 4 | 4 | 4 | 5 |
| 5,000 m | 26 | 19 | 12 | 8 | 7 | 5 | 5 | 3 |
| 7,000 m | 28 | 21 | 16 | 11 | 9 | 8 | 9 | 3 |
| 9,000 m | 29 | 24 | 18 | 15 | 13 | 15 | 16 | 6 |
| 11,000 m | 34 | 26 | 21 | 18 | 16 | 28 | 27 | 10 |
| 12,000 m | cannot start | 26 | 22 | 19 | 18 | 34 | 37 | 17 |

PROJECT.md section 10 turns this into a safe range for 20 m.

- **Slow and high** turns still dip by 20 to 35 m, because the bank starts before the angle of attack has risen.
- **From 11,000 m, at 260 to 320 m/s,** turns also move by 20 to 37 m. Bank protection is not the answer there,
  as the angle of attack is low. The cause has not been studied.
- **Climbing when slow, high and heavy** costs speed. From 11,000 m at 150 m/s with 3,000 kg of fuel, a 1,000 m
  climb lets the speed drop to 122 m/s before it recovers. It still settles in 39 s.
- **The last few degrees of a turn are slow.** Bank shrinks with the heading error, so a 20 degree turn takes
  28 s.
- **Wind:** holding height, heading and speed works in steady wind of 20 m/s. The controller holds where the
  nose points, not the path over the sea, so a side wind makes the jet drift.

## Tests

`backend/tests/test_flight_controller.py`: the step tests with the limits from section 10 plus 20%, light and
heavy, low and high, bank protection, afterburner, assisted flying, every limit, and bad input.

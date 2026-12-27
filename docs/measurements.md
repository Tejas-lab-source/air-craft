# Measured values compared with PROJECT.md

Measured on 27 December 2026 with JSBSim 1.3.3 and Python 3.12 on a Linux cloud machine.

## Differences

The owner approved these corrections, and PROJECT.md now includes them. The first column shows what it
said before.

| PROJECT.md said | Measured | Effect |
|---|---|---|
| Sections 7 and 9: `accelerations/Nz` is about **-1** in level flight, so `g = -Nz` | **+0.99**, and it rises when the nose is pulled up | The engine uses `g = +Nz`. With the minus sign, level flight would show -1 g. `accelerations/n-pilot-z-norm` is the property that reads -0.99 |
| Section 21, engine: level flight for 60 s holds height within 5 m | Trim alone: lost 2,013 m. Wings held level: 25 m. Wings and height held: 0.02 m | The engine alone cannot pass this test, so the test uses the Flight Controller |
| Section 8.1: starts from 1,000 to 12,000 m and 150 to 350 m/s are valid | 12,000 m at 150 m/s with 3,000 kg of fuel cannot be trimmed. It was the only failure on a grid of every 1,000 m and 10 m/s; with 1,500 kg all passed | Milestone 3 validation also rejects a start that cannot be trimmed. **Corrected in milestone 3:** the jet can fly there; see below |

The elevator limit of -1 to +0.44 is right, but applies to the command **plus** the trim setting.

### The start that cannot be trimmed

12,000 m, 150 m/s and 3,000 kg of fuel is not too hard for the jet. At 140 m/s it trims, and at 150 m/s it
trims when flying west and then holds its height within 0.1 m. JSBSim's search for level flight fails when the
answer is almost exactly 15.0 degrees angle of attack. A change of 1 m/s or 50 kg is enough to avoid it.

## Matches

| Value | PROJECT.md | Measured |
|---|---|---|
| Fuel flow at 7,000 m and 250 m/s | about 0.31 kg/s | 0.308 kg/s |
| Trimmed throttle, pitch and angle of attack there | 0.33, 1.7, 1.7 degrees | 0.326, 1.68, 1.68 degrees |
| Default fuel | 1,361 kg | 1,360.8 kg |
| Two main tanks | 3,162 kg | 3,162.4 kg |
| Aileron, elevator and rudder signs | Section 7 | Same |
| Afterburner above 0.5 throttle | Yes | Yes: 0.77 kg/s at 0.500, 2.40 kg/s at 0.501 |
| Repeated runs are identical | Yes | Yes, also between separate processes |
| Two jets with state reads | about 23 microseconds per step | about 20 |
| Sideslip in a steady 60 degree turn | 1 to 2 degrees | 1.6 degrees |

## Section 10 prototype

The prototype in section 27 was run unchanged. Times are until height, heading and speed all stay
within the limits in section 10.

| Change | PROJECT.md | Measured |
|---|---|---|
| Hold level for 150 s | 0 s | 0 s |
| +1,000 m | 35 s, 1 m overshoot, brief afterburner | 34.8 s, 1.0 m, throttle up to 0.54 |
| -1,000 m | 35 s, speed within 3 m/s | 35.3 s, within 3.0 m/s |
| 90 degree turn | 49 s, height within 8 m | Right 49.2 s, 2.1 m. Left 50.2 s, 8.3 m |
| +30 m/s | 10 s | 10.4 s |
| All together | 53 s, 4 g, 3.3 degrees of sideslip | 53.8 s, 3.95 g, 3.26 degrees |

## Not checked

Section 14.2 (rules pilot scores on 10 random courses): the course seeds were not saved, so the
scores are now marked provisional. Milestone 5 saves the seeds and measures them again.

## The fuel loophole of the engine model (milestone 7)

JSBSim lets a pilot save fuel by pumping the throttle. All of these fly at 7,000 m and 250 m/s with the same average
thrust of 14.4 kN:

| Throttle | Fuel flow | Against steady |
|---|---|---|
| Steady | 0.307 kg/s | |
| Up and down by 0.05, every 0.1 s | 0.300 kg/s | -2% |
| Up and down by 0.1, every 0.5 s | 0.270 kg/s | -12% |
| Up and down by 0.1, every 2 s | 0.213 kg/s | -31% |
| Up and down by 0.17, every 2 s | 0.181 kg/s | -41% |

**Cause:** when the throttle opens, the thrust arrives within about half a second, but JSBSim raises the fuel flow by
only 0.13 kg/s in every second. When the throttle closes, the flow drops at once. So short bursts of thrust are partly
free. A real engine does not do this.

**Why it matters:** an AI that collects points for saving fuel can learn this trick, and then looks better than it is.

**What we do:** the physics stays as it is. `AircraftState.fuel_needed_kgps` is what the thrust costs when it is held,
from JSBSim's own fuel use per thrust. With a steady throttle it equals the burned fuel. Evaluations report both, as
"Fuel" and "Honest fuel".

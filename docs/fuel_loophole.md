# The fuel loophole, and honest fuel

**Code:** `fuel_needed_kgps` in `backend/aircraft/simulation/jsbsim_engine.py`, `fuel_counted` in
`backend/aircraft/rl/reward.py`

## What happens

JSBSim's F-16 burns less fuel when the throttle is pumped, at the same average thrust. When the
throttle opens, the thrust is there after about half a second, but the fuel flow rises by only
0.13 kg/s in every second. When it closes, the flow drops at once. So every short burst is partly free.
A real engine does not do this.

It is like a shop where the first sips of every bottle are free: soon everybody drinks in tiny sips.

| Throttle, always with 14.4 kN on average | Fuel flow | Against steady |
|---|---|---|
| Steady | 0.307 kg/s | |
| Up and down by 0.1, every 0.5 s | 0.270 kg/s | -12% |
| Up and down by 0.1, every 2 s | 0.213 kg/s | -31% |
| Up and down by 0.17, every 2 s | 0.181 kg/s | -41% |

An AI that earns points for saving fuel finds this trick. `stage3-1` did.

## What we do

The physics stays as it is. **Honest fuel** is what the thrust costs in an engine that runs steadily:
the average thrust of the last 10 seconds, times the engine's average fuel use for that thrust.

The average matters. A first version multiplied both at every moment. This engine is more efficient at
high power, so short bursts still looked up to 4% cheaper, and the test failed.

**Reward version 3** counts honest fuel. Fuel points in 100 s of level flight at 250 m/s:

| Pumping | Version 2 (tanks) | Version 3 (honest) |
|---|---|---|
| None | -3.07 | -3.08 |
| 0.05, every 4 s | -2.78 | -3.12 |
| 0.1, every 4 s | -2.13 | -3.23 |
| 0.17, every 4 s | -1.81 | -3.34 |

With version 2 pumping pays. With version 3 it always costs a little.
`test_pumping_the_throttle_no_longer_pays` checks it.

## What it changes for the pilots

Validation courses, everybody scored with version 3:

| Pilot | Courses | Score | Against the tuned rules pilot (95% interval) |
|---|---|---|---|
| Tuned rules pilot | 100 | 114.1 | |
| `waypoint-1` | 100 | 110.9 | -3.15 (-3.35 to -2.95) |
| `stage3-1` | 50 | 111.0 | -3.30 (-3.66 to -2.95) |

With version 2, `stage3-1` was only 0.44 points behind. Most of its gain was the trick.

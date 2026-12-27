# stage3-1 against tuned_rules: validation seeds

Stage 3, 100 scenarios (seeds 1000000 to 1000099), afterburner off, waypoint reward version 2 for every pilot.

## Results

Mean (spread), then the worst case. Spread is one standard deviation. For speeds and distances, the lowest value is shown.

| | stage3-1 | tuned_rules |
|---|---|---|
| Courses completed | 100% | 100% |
| Crash rate | 0% | 0% |
| Total reward | 113.8 (4.9), 102.3 | 114.2 (5.0), 102.6 |
| Reward with honest fuel | 111.8 (5.0), 100.2 | 114.2 (5.0), 102.5 |
| Waypoints reached | 5.00 (0.00), 5.00 | 5.00 (0.00), 5.00 |
| Time (s) | 390.6 (33.6), 484.2 | 391.4 (28.7), 449.1 |
| Fuel (kg) | 132.2 (17.5), 218.4 | 134.2 (11.8), 168.7 |
| Honest fuel (kg) | 152.0 (20.4), 231.1 | 135.2 (12.0), 168.9 |
| Limit violations (decisions) | 0.00 (0.00), 0.00 | 0.00 (0.00), 0.00 |
| Action roughness (x 1000) | 3.54 (0.88), 5.53 | 1.32 (0.33), 2.25 |
| Throttle travel (per second) | 0.080 (0.020), 0.129 | 0.006 (0.001), 0.011 |
| Speed (m/s) | 256 (17), 225 | 255 (0), 254 |
| Speed in climbs (m/s) | 241 (20), 200 | 253 (1), 250 |
| Speed in descents (m/s) | 256 (16), 220 | 256 (2), 252 |
| Closest distance to the other jet (m) | - | - |
| Gate of stage 3 | not passed | passed |

## stage3-1 minus the others

Mean difference on the same scenarios, with its 95% bootstrap interval. If the interval contains 0, the difference may be chance.

| Compared with | Reward | Reward with honest fuel | Time (s) | Fuel (kg) | Honest fuel (kg) | Better reward on |
|---|---|---|---|---|---|---|
| tuned_rules | -0.44 (-0.62 to -0.26) | -2.32 (-2.52 to -2.13) | -0.8 (-5.5 to +3.9) | -2.0 (-4.7 to +0.7) | +16.8 (+13.8 to +19.9) | 31 of 100 |

## Decision (PROJECT.md section 16.3)

Against tuned_rules: **NOT ACCEPTED**

- yes: crash rate 0.0%, baseline 0.0%: must not be higher
- yes: completion rate 100.0%, baseline 100.0%: must not be lower
- NO: score difference -0.44, 95% interval -0.62 to -0.26: must be above zero


## In which conditions

Reward of stage3-1 minus tuned_rules, for the lower and the upper half of the scenarios.

| Condition | Split at | Lower half | Upper half |
|---|---|---|---|
| Wind | 10 m/s | -0.51 (-0.76 to -0.28) | -0.37 (-0.64 to -0.10) |
| Fuel at the start | 2350 kg | -0.33 (-0.57 to -0.09) | -0.55 (-0.81 to -0.29) |
| Start height | 6836 m | -0.40 (-0.67 to -0.13) | -0.49 (-0.72 to -0.25) |
| Climbs in the course | 1068 m | -0.35 (-0.59 to -0.11) | -0.53 (-0.81 to -0.27) |

![Difference on every scenario](differences.png)

## One flight next to the other

Seed 1000069, the scenario with the middle difference, so neither the best nor the worst case.

![One flight of both pilots](flight.png)

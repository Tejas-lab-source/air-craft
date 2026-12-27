# Training log

One entry for every training run. Add new ones at the end, and change one thing at a time.

Machine for all runs so far: cloud computer with 4 virtual cores (Intel Xeon 2.3 GHz), no GPU. Afterburner off.

| Run | Stage | Starts from | What it tries | Decisions | Time | Gate on 100 validation seeds |
|---|---|---|---|---|---|---|
| `hold-1` | 1 | Nothing | Settings of PROJECT.md 15.3, hold reward version 2 | 3.01 million | about 30 min | **Passed:** 100% on target, 0 failed |
| `waypoint-1` | 2 | `hold-1` | The same settings | 3.01 million | about 40 min | **Passed:** 100% of waypoints, 0 failed |

A job that only tested pause and resume was deleted.

## Checks before training

| Check | Result |
|---|---|
| Gymnasium `check_env`, stages 1 and 2 | Passes without warnings |
| Rules pilot through the AI's action format, 100 validation courses (stage 3) | 113.7 points, the same as the normal rules pilot |
| Speed with 1, 2, 4 and 6 processes, stage 1 | 1,395, 2,801, 3,013 and 3,807 decisions a second |
| The same, stage 2 | 1,403, 2,650, 2,729 and 3,622 decisions a second |

Training itself ran at about 2,000 decisions a second with 6 processes, because the network needs time to learn as well.

## Scores on the 100 validation seeds, afterburner off

| Task | Pilot | Reward (spread) | Result | Time | Fuel |
|---|---|---|---|---|---|
| Stage 1: hold | Random actions | 354.9 (100.7) | 0% on target | 120 s | 14.1 kg |
| | Rules pilot | 1,096.1 (36.1) | 100% on target | 120 s | 42.3 kg |
| | `hold-1` | **1,099.7** (41.7) | 100% on target | 120 s | 38.8 kg |
| Stage 2: waypoints, calm | Rules pilot | 113.5 (4.8) | 500 of 500 waypoints | 397.4 s | 142.0 kg |
| | `hold-1`, never trained on waypoints | 113.2 (5.0) | 500 of 500 waypoints | 403.6 s | 135.1 kg |
| | `waypoint-1` | **113.6** (4.8) | 500 of 500 waypoints | 395.5 s | 137.8 kg |
| Baseline courses (stage 3: wind, varied fuel) | Random actions | -341.4 (44.5) | 0.8% of waypoints | | |
| | Rules pilot | 113.7 (4.9) | 500 of 500 waypoints | 397.6 s | 139.0 kg |

Differences on the same courses, with the 95% bootstrap interval:

| Compared | Difference | Interval |
|---|---|---|
| `waypoint-1` minus rules pilot | +0.10 | -0.06 to +0.25: **no real difference** |
| `hold-1` minus rules pilot | -0.31 | -0.47 to -0.15 |
| `waypoint-1` minus `hold-1` | +0.42 | +0.27 to +0.56: training helped a little |

## hold-1

![Learning curves of hold-1](images/training_hold-1.png)

1. **Up to 0.5 million decisions** it learned height and heading.
2. **Until 1.1 million** the reward looked good (about 950), but nothing was on target: the jet flew 30 to 67 m/s too
   slowly. In training, PPO adds random changes to every action. Random throttle changes are cut off at the dry limit, so
   the jet slowed down whatever small speed action the network chose, and it saw no reason to change it.
3. **At about 1.2 million** the random changes had become small enough. It discovered the speed control and passed the
   gate from 1.4 million on.

![hold-1 next to the rules pilot](images/hold-1_flight.png)

**Weakness:** the throttle flickers between about 0.25 and 0.5. The speed stays steady, but it is not a nice way to treat
an engine. The smoothness penalty is too small to stop it.

## waypoint-1

![Learning curves of waypoint-1](images/training_waypoint-1.png)

- **The gate was already passed before this training.** A waypoint reaches the AI as "this direction, height and speed",
  which is what `hold-1` had learned. So passing the gate of stage 2 is not proof that stage 2 taught much.
- **There is little left to gain in calm air.** The course itself gives about 147 points, the same for
  everybody who finishes. Only about -34 for fuel and time can be improved.
- After 2.6 million decisions it got slightly worse. The saved model is the best checkpoint, from 2.4 million.
- **It does not keep the goal speed.** The waypoint reward does not ask for it. The AI flies about 4 to 7 m/s faster on
  straight legs and slows down in climbs, to 157 m/s in one case.
- In preset 1 without afterburner it beats the rules pilot by 52 s (927.0 against 978.9 s), with 27.6 kg more fuel. That is
  not a fair contest: the rules pilot always keeps 250 m/s, and the long legs reward flying faster.
- It has never seen another aircraft in training, so it does not avoid one.

# Training log

One entry for every training run. Add new ones at the end, and change one thing at a time.

Machine for all runs so far: cloud computer with 4 virtual cores (Intel Xeon 2.3 GHz), no GPU. Afterburner off.

| Run | Stage | Starts from | What it tries | Decisions | Time | Gate on 100 validation seeds |
|---|---|---|---|---|---|---|
| `hold-1` | 1 | Nothing | Settings of PROJECT.md 15.3, hold reward version 2 | 3.01 million | about 30 min | **Passed:** 100% on target, 0 failed |
| `waypoint-1` | 2 | `hold-1` | The same settings | 3.01 million | about 40 min | **Passed:** 100% of waypoints, 0 failed |
| `stage3-1` | 3 | `waypoint-1` | Reward version 2, the same settings | 3.01 million | about 45 min | **Not passed:** 113.81, tuned rules pilot 114.25 |
| `stage3-2` | 3 | `waypoint-1` | As `stage3-1`, learning rate 0.0001 instead of 0.0003 | 3.01 million | about 65 min | **Not passed:** 113.14, tuned rules pilot 114.25 |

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

## Stage 3: the AI does not beat the rules pilot

**The baseline first.** On training seeds 0 to 99, the rules pilot was flown at fixed speeds:

| Speed (m/s) | 220 | 240 | 245 | 250 | **255** | 260 | 265 | 270 | 280 | 300 | 320 | Goal speed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Reward | 112.04 | 113.80 | 114.18 | 114.46 | **114.58** | 114.45 | 114.16 | 113.83 | 113.09 | 111.22 | 108.77 | 113.60 |

(Measured with reward version 1. The rules pilot flies so smoothly that version 2 costs it about the same at every speed.)

**Results on the 100 validation seeds**, all with reward version 2 and afterburner off. The differences are against the
tuned rules pilot, with their 95% interval:

| Pilot | Reward | Difference | Reward with honest fuel | Fuel burned / needed | Throttle travel per second |
|---|---|---|---|---|---|
| Tuned rules pilot, 255 m/s | **114.2** | | **114.2** | 134 / 135 kg | 0.006 |
| Normal rules pilot | 113.5 | -0.79 | 113.4 | 139 / 140 kg | 0.005 |
| `hold-1` | 106.6 | -7.66 | 105.1 | 133 / 148 kg | 1.247 |
| `waypoint-1`, before stage 3 | 112.9 | -1.35 (-1.54 to -1.17) | 111.6 | 136 / 149 kg | 0.128 |
| `stage3-1` | 113.8 | -0.44 (-0.62 to -0.26) | 111.8 | 132 / 152 kg | 0.080 |
| `stage3-2` | 113.1 | -1.11 (-1.34 to -0.88) | 111.1 | 129 / 150 kg | 0.089 |

Both models are **rejected** by the rules of section 16.3. The final test seeds were not used.
The full report of `stage3-1` is in [reports/stage3-1](reports/stage3-1/report.md).

### Why: the AI found a loophole in the engine model

JSBSim gives free fuel to a pilot that pumps the throttle, see [measurements](measurements.md). `stage3-1` switches between
full and zero throttle about every 5 seconds in level flight. It burns 132 kg, but its thrust is worth 152 kg.

![stage3-1 next to the tuned rules pilot](reports/stage3-1/flight.png)

- With honest fuel, `stage3-1` is 2.3 points worse than the tuned rules pilot. Compared with `waypoint-1`, it gained 0.91
  points, but only 0.18 with honest fuel. So stage 3 taught it mostly the trick.
- PPO's random tries pump the throttle too. On 20 seeds, the last network of `stage3-1` scores 115.4 with random tries and
  118 kg burned, but 114.0 and 146 kg without them. Training therefore improves a score that a real flight cannot reach,
  which is why the training curve rises while the validation curve falls.

![Learning curves of stage3-1](images/training_stage3-1.png)

![Learning curves of stage3-2](images/training_stage3-2.png)

### The flicker

The smoothness penalty went from -0.005 to -0.05. With the old value, all the flicker of `waypoint-1` cost 0.1 points in a
flight. With the new one it costs 1 point, about as much as the gap between the normal and the tuned rules pilot. A much
larger value would mostly punish the random tries that PPO needs.

| | Before (`waypoint-1`) | After (`stage3-1`) | Tuned rules pilot |
|---|---|---|---|
| Throttle travel per second | 0.128 | 0.080 | 0.006 |
| Action roughness (x 1000) | 4.85 | 3.54 | 1.32 |

So the throttle moves 37% less, but the flicker is **not fixed**. Pumping the throttle earns more fuel points than the
penalty takes away.

### What to try next

Score the fuel that the thrust needs (`fuel_needed_kgps`) instead of the fuel that JSBSim burns, as reward version 3. Then
pumping earns nothing, and the AI has to find real savings. This changes the meaning of the fuel part, so it needs the
owner's approval. More training with the present reward would mostly teach the trick better.

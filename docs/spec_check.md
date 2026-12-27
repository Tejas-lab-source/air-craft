# PROJECT.md against the code

Checked in milestone 12 with JSBSim 1.3.3 on a Linux cloud machine. PROJECT.md was not changed for these
points: the owner decides.

## VERIFIED values: all match, except one speed

| Value | PROJECT.md | Measured now |
|---|---|---|
| G in level flight | about +0.99 | 0.99 |
| Default fuel, two main tanks | 1,361 and 3,162 kg | 1,360.8 and 3,162 kg |
| Fuel flow at 7,000 m and 250 m/s | about 0.31 kg/s | 0.31 kg/s |
| Afterburner above 0.5 throttle | yes | 0.77 kg/s at 0.500, 2.40 kg/s at 0.501 |
| Sideslip in a steady 60 degree turn | 1 to 2 degrees | 1.6 degrees |
| Turning radius there | about 3.7 km | 3.68 km, calculated |
| Start at 12,000 m, 150 m/s, 3,000 kg | cannot be trimmed flying east | same; it trims at 140 m/s, and flying west |
| Repeated runs | identical | identical |
| Controller step tests | section 10 | all pass; for example 49.0 and 49.8 s for the 90 degree turns |
| **Two jets, per step** | **about 23 microseconds** | **about 36.** Milestone 1 measured 20. It depends on the machine; a race still runs 74 times faster than real time |

These are not marked VERIFIED, but were measured again too, on all 100 validation courses. Every number is the same:

| Pilot | Reward version | PROJECT.md | Measured now |
|---|---|---|---|
| Rules, afterburner off | 1 | 113.7 (4.9), 397.6 s, 139.0 kg | the same |
| Rules, afterburner allowed | 1 | 112.4 (5.3), 397.5 s, 152.2 kg | the same |
| Tuned rules | 2 | 114.2 (5.0), 391.4 s, 134.2 kg | the same |
| Rules, afterburner off | 2 | 113.5 (4.9), 397.6 s, 139.0 kg | the same |
| Tuned rules | 3 | 114.1 | the same |

## Contracts and settings that match

Controller and training settings, sensor values, reward version 1 and the hold reward, the scenario of section
8.1, all six presets, start limits, distances between waypoints, the event names, the 42 numbers and three
outputs, the seeds, the 0.25 s and 0.5 s limits, the snapshot rates, and every REST address.

## Differences for the owner to approve

### The code does something else

| # | PROJECT.md | Code | Suggestion |
|---|---|---|---|
| 1 | Section 5: drei and Terra Draw | Neither is used. React Router is used. Open since milestone 9 | Correct the table |
| 2 | Section 17.3: only `storage/` touches data files | It builds every path and checks every ID, but `rl/`, `evaluation/`, `recording/`, `control/` and `api/routes/scenarios.py` write some files themselves | Say "only `storage/` builds paths", or move the writing in a later task |
| 3 | Section 3, rule 8: only the engine module knows feet and pounds | `simulation/units.py` holds the factors. Only the engine imports it | Name both files |
| 4 | Section 19.5: charts for every logged value | Episode length has no chart, and the speed is a number | Accept, or add the chart |
| 5 | Section 17.2: a snapshot is about 0.8 kB, and 10 minutes 14 MB | 1.07 kB, so about 19 MB. Packed, a race of 16 minutes needs 1.6 MB | Correct the numbers |
| 6 | Section 16.3: later, the best accepted model must also be beaten | Built, but never used so far, because no model is accepted | None |

### The code has more than PROJECT.md says

| # | What | Since |
|---|---|---|
| 7 | End reason `stopped`; messages `player_state`, `status` and `fuel` on the WebSocket | Milestones 8 and 9 |
| 8 | A pilot may also return an assist target or direct controls (section 13.1 shows only `Target`) | Milestone 8 |
| 9 | Your own reward versions begin at 101 and are kept in `data/rewards` | Milestone 11 |
| 10 | Older evaluations do not count when the judging reward version changes | Milestone 11 |
| 11 | `quick_race`, a read-only scenario beside the six presets | Milestone 10 |

### PROJECT.md is out of date or uses two words

| # | Where | Suggestion |
|---|---|---|
| 12 | Section 15.3: "These settings have not been trained yet" | Four trainings used them; `docs/training_log.md` has the results |
| 13 | Section 14.2: "PROVISIONAL", and "in milestone 5, save the seeds" | Done. Only the old prototype table is provisional |
| 14 | Section 6, folder list | Some names differ: `pages/Home.tsx` instead of `Landing`. `evaluation/comparison.py`, `config/reward.waypoint.v2.json` and `v3`, and the folders `play/`, `train/` and `home/` are missing |
| 15 | Preset names say "carrier support", but the ship is called "Radar support ship" on the pages | Rename the presets to "ship support". The names are part of the contract example, so they were left alone |

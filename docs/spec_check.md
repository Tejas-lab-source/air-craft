# PROJECT.md against the code

Checked in milestone 12 with JSBSim 1.3.3 on a Linux cloud machine. The owner decides about every difference.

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
| **Two jets, per step** | **about 23 microseconds** | **about 36.** Milestone 1 measured 20. PROJECT.md now has both values and says that they depend on the machine. A race still runs 74 times faster than real time |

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

## Decided by the owner

| Difference | Decision |
|---|---|
| Two jets per step: 23 or 36 microseconds | Both values stay, marked as dependent on the machine |
| drei and Terra Draw were listed but not used | Removed from section 5 |
| "Carrier" and "ship" for the same thing | "Ship" in all names and texts. JSON fields and code keep `carrier`. Section 26 explains the nickname "god mode" |
| Other modules built paths of data files | `storage/` owns all data paths and ID checks (section 17.3). The code follows it, and `test_storage_rule.py` checks it |

Recordings keep the scenario name of their day, so older ones still say "carrier support".

## Approved by the owner, now in PROJECT.md

| # | PROJECT.md said | Code | What changed |
|---|---|---|---|
| 1 | Section 3, rule 8: only the engine module knows feet and pounds | The factors are in `simulation/units.py`, which only the engine imports | Name both files in the rule |
| 2 | Section 6, folder list | `pages/Home.tsx` instead of `Landing`. `evaluation/comparison.py`, reward versions 2 and 3, and `play/`, `train/` and `home/` are missing | Correct the list |
| 3 | Section 13.1: a pilot returns a `Target` | It may also return an assist target or direct controls, for a person who flies | Add both |
| 4 | Section 14: nothing about own reward versions | They begin at 101 and are in `data/rewards` | Add it |
| 5 | Section 14.2: "PROVISIONAL", "in milestone 5, save the seeds" | Done in milestone 5 | Keep "provisional" only for the old prototype table |
| 6 | Section 15.3: "These settings have not been trained yet" | Four trainings used them | Point to `docs/training_log.md` |
| 7 | Section 16.3: the best accepted model must also be beaten | Built, but never needed, because no model is accepted | Keep both as they are |
| 8 | Section 16: nothing about a new judging reward version | Older evaluations then stop counting | Add it |
| 9 | Section 17.2: a snapshot is about 0.8 kB, 10 minutes 14 MB | 1.07 kB, about 19 MB. Packed, 16 minutes need 1.6 MB | Correct the numbers |
| 10 | Sections 8 and 18.2: no end reason `stopped`, and no messages `player_state`, `status` and `fuel` | All are used | Add them to the contracts |
| 11 | Section 19.5: charts for every logged value | Episode length has no chart, and the speed is a number | Keep the code, and say "charts for the values that help to judge a training" |
| 12 | Section 11: six presets | `quick_race` is a seventh built-in scenario, made for Play | Mention it beside the six |
| 13 | Section 5 does not name React Router | It is used for the addresses of the pages | Add it to the table |

No code changed for these 13. **No difference is open.**

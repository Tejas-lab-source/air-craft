# Baseline: the rules pilot

**Why:** a trained model is only good if it beats something simple on the same courses. **The numbers to beat are those
with afterburner off.**

**What was flown:** the 100 validation seeds of PROJECT.md section 16.1 (1,000,000 to 1,000,099), each with afterburner
allowed and off. One jet, 5 waypoints 15 to 25 km apart, with random start, wind up to 20 m/s and 1,500 to 3,000 kg of
fuel.

| | Afterburner allowed | Afterburner off |
|---|---|---|
| Courses finished | 100 of 100 | 100 of 100 |
| Waypoints reached | 500 of 500 | 500 of 500 |
| Crashes or other early endings | 0 | 0 |
| Time: mean (spread), range | 397.5 s (36.8), 314.3 to 494.0 | 397.6 s (36.9), 314.5 to 494.1 |
| Fuel: mean (spread), range | 152.2 kg (17.3), 109.8 to 204.7 | 139.0 kg (16.3), 92.5 to 204.7 |
| **Reward:** mean (spread), range | 112.4 (5.3), 101.1 to 125.3 | **113.7** (4.9), 102.3 to 125.6 |

Spread is one standard deviation. Without afterburner the pilot is 0.1 s slower and uses 13 kg (9%) less fuel.

The result of every seed is in [baseline_rules_pilot.json](baseline_rules_pilot.json). The rewards come from
`python -m aircraft.cli score rules --stage 3`.

**Repeat it** from the `backend` folder (about 3 minutes with 4 processes on a cloud machine):

```
python -m aircraft.cli baseline
```

It writes `data/baselines/rules_pilot.json`. `--calm` switches the wind off, and `--count 10` flies only the first 10
seeds.

## The six presets as races

Rules pilot against rules pilot, seed 42, afterburner allowed. Both jets reach all 5 waypoints in every race.

| Preset | Winner | Time A / B | Fuel A / B | Closest | Own radar A / B | Carrier A / B |
|---|---|---|---|---|---|---|
| 1 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | 191 / 193 s | 0 / 0 s |
| 2 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | 191 / 193 s | 978 / 0 s |
| 3 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | 191 / 193 s | 0 / 978 s |
| 4 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | 191 / 193 s | 64 / 0 s |
| 5 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | 191 / 193 s | 0 / 64 s |
| 6 | A, by 0.008 s | 978.78 / 978.79 s | 331.6 / 332.3 kg | 43.1 km | **54 / 57** s | 0 / 0 s |

- **Preset 6 shows its jamming.** Presets 1 and 6 differ only by jamming, and the contact is about 70% shorter: 54 and
  57 s instead of 191 and 193 s. The contacts are also less precise, with an error of 500 m instead of 100 m.
- **The courses are equally long:** 242,751 and 242,752 m. A wins by one time step (0.008 s), so between two
  equal pilots the race is a dead heat.
- **Contacts never change these races.** The rules pilot reacts below 15 km, and the jets stay 43 km apart. That is why
  all six races have the same times.

Until this was corrected, B's course was 521 m shorter and B always won by 2.1 s, and the radars reached 80 km, so
that the jammed ones never saw anything.

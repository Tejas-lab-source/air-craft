# The race loop, events and endings

**Files:** `backend/aircraft/simulation/runner.py`, `backend/aircraft/simulation/events.py`, values in
`config/events.v1.json`

**Why:** every run, live or for training, uses this one loop. The referee watches the true world and decides what
counts.

**One step, 120 times a second:** pilots decide (every 12th step), controllers work the stick, both jets move, sensors
look, the referee checks, and a snapshot is made (every 4th step).

```python
simulation = Simulation(scenario, {"A": pilot_a, "B": pilot_b}, seed=42)
for message in simulation.messages():   # snapshots and events, in time order
    ...
simulation.result
```

## Events

| Event | When |
|---|---|
| `waypoint_reached`, `course_finished` | Within 1,000 m of the waypoint, height included |
| `contact_found`, `contact_lost` | The jet's first contact from any source, and when none is left |
| `carrier_link_lost`, `carrier_link_restored` | The supported jet crosses the data-link limit |
| `too_close` | The jets come within 1,000 m |
| `fuel_low`, `fuel_empty` | Below 300 kg, and empty |
| `limit_exceeded` | Above 9 g or 25 degrees angle of attack |
| `left_map`, `crashed`, `run_ended` | Outside the map, at sea level or in a collision, and the end |

Each is reported when it begins, not again while it lasts.

## How a run ends

All jets finished, a crash, a collision (within 50 m), a jet left the map, a jet has no fuel, the time limit, or an
error in the simulation.

**When one jet finishes first,** its time, fuel and legs are frozen. It then circles near its last waypoint until the
other one is done. Removing it would make it vanish from the other jet's radar, and stopping the run would throw away
the second jet's result. While it waits, leaving the map or running out of fuel no longer ends the run.

**Winner:** the first to finish. If nobody finished and only one jet failed, the other wins. After a collision, a time
limit without a finisher, or a tie, nobody wins.

## Fuel

Fuel is added up at every step, for each leg from one waypoint to the next. The legs add up to the total. The last leg
may be unfinished.

**Tests:** `backend/tests/test_race.py`: every event and every ending.

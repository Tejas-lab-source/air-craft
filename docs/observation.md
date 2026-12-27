# Observation

**File:** `backend/aircraft/rl/observation.py`

**Why:** a neural network needs the same list of numbers every time. These 42 numbers are everything a pilot may know.

| | |
|---|---|
| **In** | The jet's own state, its `Goal`, its previous action, its radar `Tracks` and the map size |
| **What happens** | Each value is scaled, clipped to -1 to 1, and put in its fixed place |
| **Out** | 42 numbers, version 1. The table is in PROJECT.md section 13.2 |

The true state of the other jet is not an input, so it cannot leak in by mistake. When a contact is not available, its 8
numbers are all 0.

`Goal` comes from outside: direction, distance, height, speed, share of the course left, and the next turn. Waypoint
tracking (milestone 5) will fill it in. For the hold task, `hold_goal` makes one from a target.

**Example:** at 7,000 m the first number is 0.7, because height is divided by 10,000 m.

**Tests:** `backend/tests/test_observation.py`: every number against a hand calculation, 500 extreme states, all six
presets, and the leak test. That one flies a preset twice with the undetected jet moved, and the other jet's
observations must be exactly equal.

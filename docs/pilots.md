# Pilots

**Folder:** `backend/aircraft/pilots/`, values in `config/rules_pilot.v1.json`

**Why:** a race needs somebody who decides where to fly. Every pilot has the same two functions, so the rules pilot, a
trained model and a human can later be swapped freely.

| | |
|---|---|
| **In** | An `Observation`: the jet's own state, its goal, its radar tracks and the map. Nothing else |
| **What happens** | The pilot decides, 10 times a second |
| **Out** | A `Target`: height, heading and speed. The Flight Controller does the rest |

`Observation.vector()` gives the same knowledge as the 42 numbers of section 13.2. A pilot gets the object and not only
the numbers, because the numbers do not contain the compass heading that a `Target` needs.

## The rules pilot

1. **Fly to the next waypoint**, at its height and at the start speed.
2. **If the waypoint is inside the turning circle**, turning towards it would circle around it for ever. The pilot flies
   straight on until there is room, then turns back. After every miss it takes more room.
3. **If a contact is closer than 15 km**, change height by 500 m, and return to the course when it is farther than 20 km.
   - Clearly above the contact: go up. Clearly below: go down.
   - About the same height: up if the contact is in the east, down if it is in the west. The direction from A to B is
     always opposite to the direction from B to A, so two jets always choose different sides.

An earlier rule, "eastbound goes up", made two crossing jets both go up, and they collided. A test now covers this.

If only one of the two jets sees the other, only one changes height.

**Tests:** `backend/tests/test_rules_pilot.py`: 10 calm courses, waypoints inside the turning circle, wrong heights, wind
of 60 m/s, head-on and crossing jets, and proof that an undetected jet changes nothing.

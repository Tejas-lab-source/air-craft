# Radar, ship support and jamming

**Folder:** `backend/aircraft/sensors/`, values in `config/sensors.v1.json`

**Why:** no pilot may know the true position of the other jet. It only knows what a radar tells it, and radar is
late, imprecise and limited. JSBSim has no radar, so this is our own model.

**Ship support** is extra radar information that a support ship sends to one jet. In JSON fields and in the code, the
ship is called `carrier`.

| File | What it does |
|---|---|
| `radar.py` | Can the jet's own radar see the target? Range and a cone around the nose |
| `carrier.py` | Is the target in the ship's coverage, and does the supported jet receive its data? |
| `errors.py` | One sensor: update rate, delay, position error, missed updates and forgetting |
| `suite.py` | All sensors of a run. The only place where the true world becomes contacts |

```python
sensors = Sensors(scenario, seed=42, config=load_sensor_config())
sensors.update(world.steps, world.states)   # at every world step, from step 0
sensors.tracks("A").carrier                 # a Track, or None
```

**In:** the true state of both jets. **Out:** for each jet, one slot for its own radar and one for its ship. A slot
holds a contact (position, source, age, error) and a closing speed, or nothing.

## Preset 4 in flight

Both jets hold their start course. The ship supports A.

| Time | What happens |
|---|---|
| 0 s | A is linked to the ship. B is outside coverage, and 192 km away, too far for A's own radar |
| 183 s | Both jets see each other with their own radar (120 km), until about 251 s |
| 581 s | B flies into the ship's coverage. A gets its first contact at 582.5 s |
| 608 s | A flies out of data-link range. The last contact grows old |
| 616 s | The last report is 10 s old, so the contact is dropped |

The own radars lose the contact when the other jet leaves the cone in front of the nose. The jets pass 88 km apart, so
jammed radars (60 km, preset 6) see nothing in this flight. In a real race the jets come closer, see
[the baseline page](baseline.md).

## Rules that stop leaks

- **Closing speed** is the slope of a straight line through the reports of the last 10 s. It never uses the true speed,
  and is 0 until two reports exist. Using only the last two reports would mostly show their errors: about 280 m/s for
  a ship.
- **Every sensor has its own random numbers,** made from the seed, the jet and the source. It draws four at every update,
  whether it sees something or not. Without this, an unseen jet would shift the errors of later reports.

## Choices that PROJECT.md leaves open

- Own-radar range and cone are 3D: they include height and where the nose points. Bank does not matter.
- Ship limits are measured along the surface, so they are exactly the circles on the map.
- The position error applies separately to east, north and height.
- Jamming affects only the jet's own radar, because the scenario marks that radar as jammed. A ship still works.
- Coverage and data link are checked when the ship measures, not again half a second later when the report arrives.
- `age_s` counts from the measurement, so a new ship report is already 0.5 s old.
- The horizon is ignored: over a curved Earth, a real ship would not see a very low jet far away.

**Tests:** `backend/tests/test_sensors.py`.

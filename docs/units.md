# Units

**File:** `backend/aircraft/simulation/units.py`

**Why:** JSBSim works in feet and pounds; the rest of the project uses metres and kilograms.
Mixing them up is an easy and dangerous mistake, so every conversion lives in one small file that
only the engine may import. A test checks that rule.

| Function | In | Out |
|---|---|---|
| `feet_to_metres`, `metres_to_feet` | Length, or speed per second | The same in the other unit |
| `pounds_to_kg`, `kg_to_pounds` | Mass | The same in the other unit |
| `pounds_force_to_newtons` | Thrust | Newtons |

**Example:** `metres_to_feet(7000)` gives `22965.88`.

**Tests:** `backend/tests/test_units.py`, against published values and there-and-back.

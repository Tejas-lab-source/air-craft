# JSON messages

**Folder:** `backend/aircraft/contracts/`

**Why:** files, the browser and the simulation all exchange JSON. These models say exactly what each message may
contain, so a mistake is found at the door and not deep inside a run.

| File | Messages |
|---|---|
| `scenario.py` | A scenario |
| `run_request.py` | Start a run: scenario, seed, speed and pilots |
| `snapshot.py` | The state at one moment, with radar contacts |
| `commands.py` | `control`, `assist`, `pause`, `resume`, `stop`, `set_speed` |
| `events.py` | Events and error replies |

- **In:** JSON text. **Out:** a Python object that cannot be changed, or an error that names the field.
- Unknown fields, text in place of a number, NaN and infinity are rejected.
- Only the messages exist. Nothing sends them yet; the API is milestone 8.
- The `source` of a contact is `own` for the jet's own radar, or `carrier` for a support ship.

**Example:** `COMMAND.validate_json('{"type": "set_speed", "speed": 9}')` fails, because the limit is 8.

**Tests:** `backend/tests/test_contracts.py` reads the examples straight from PROJECT.md section 8. If the document and
the models disagree, the test fails.

# The web page

**Code:** `frontend/`, `backend/aircraft/api/schema.py`, `backend/aircraft/api/start.py`, `start.cmd`

## What it is and why

The page shows what the server sends and sends back what the user wants. It calculates no physics, no
radar and no AI (golden rule 2). Page 2, `/simulate`, is built up to its 2D half. The 3D view and
replays are part B. The other addresses exist and say that they are not finished.

## Start it

```
.\start.cmd
```

It starts the server (port 8000) and the page (port 5173) and opens the browser. Ctrl+C stops both.
On Linux: `python -m aircraft.cli start` from `backend`. If either part is killed, nothing stays
behind, because the page's process watches the server's process.

After pulling a new version, run `npm ci --prefix frontend` again if `package-lock.json` has changed.

## How the parts work together

```mermaid
flowchart LR
  F["Form fields"] <--> S["setup store"] <--> M["Map handles"]
  S -- validate --> API["Server"] -- "problems by path" --> S
  API -- WebSocket --> L["live store"] --> M
  L --> P["Panels, events, controls"]
```

**One path for everything.** `aircraft[1].fuel_kg` names a value of the scenario. The field, the
handle on the map and the server's error message all use that same path. So the map and the numbers
cannot disagree, and an error always finds its field.

**Example.** You drag jet B. The map writes `aircraft[1].start.lat` to the store. The latitude field
reads the same place, so it changes at once. After 0.25 s without a change the page asks
`/api/scenarios/validate`. The server answers with an error for `aircraft[1].start.lat`, and exactly
that field turns red.

| File | Job |
|---|---|
| `store/setup.ts` | The race that is being prepared, and its problems |
| `store/live.ts` | The run that is shown, and its connection |
| `store/frames.ts` | Smooth movement: draws 67 ms in the past, between two known states |
| `store/fuel.ts` | Fuel per leg, from the tank readings |
| `map2d/content.ts` | What the map shows, as plain lists that tests can check |
| `map2d/scene.ts`, `style.ts` | MapLibre: draws those lists |
| `services/` | REST and WebSocket |

## Types come from the backend

The backend describes every message in `src/types/openapi.json`. FastAPI leaves out WebSocket
messages, so `api/schema.py` adds them. `api.ts` is generated from that file.

After changing a contract:

```
python -m aircraft.cli export-schema
npm run types
```

The first command runs in `backend`, the second in `frontend`. A backend test fails when the
description is old, and CI fails when `api.ts` was not generated from it.

## The map

- The coastline is Natural Earth's 1:10m map (public domain), cut to 0–30° N and 70–106° E, in
  `map2d/coast.json`. `scripts/make_coast.mjs` made it. A battle area outside this box shows no coast.
- The map needs no internet and no key.
- **True position:** a filled jet. **Contact:** a dashed, hollow diamond in the colour of the jet that
  *sees* it, with "radar" or "ship" as its source. It stands where the sensor believes the jet is.
- A jammed radar is drawn with half its range. The factor is read from `config/sensors.v1.json`.
- Dragging a corner of the battle area keeps the centre. The centre itself is typed.
- Positions are drawn with simple formulas that differ from the server's by less than 400 m, which is
  under a pixel at normal zoom. Only the server's exact check decides what is allowed.

## Good to know

- Starting an edited scenario saves it first, because a run is started by the ID of a scenario.
- After a **reload** of the page during a run, the fuel of legs that began before is shown as "–". The
  page did not see those tank readings. When the run ends, the server's exact result fills all legs.
- Without a page the run goes on. The page finds it again after a reload.
- Speed 0.5 to 8 can be changed during the run.

## Choices that differ from the plan

- **Terra Draw is not used.** MapLibre's own markers can be dragged, which is all that this page needs.
- **TypeScript 5.9 and not 7**, because the type generator needs version 5.
- **React Router** was added for the page addresses.

## How it is tested

- `npm test`: form validation, map and numbers in step, contacts apart from true jets, dragging,
  locked fields, reconnecting, headings across north, fuel per leg.
- `backend/tests/test_frontend.py`: types up to date; on Windows `start.cmd` starts both parts, and
  stopping or killing the server leaves no process.
- By hand in a real browser against the real server: every kind of handle, a full race at speed 8, a
  cut connection, a reload during a run. This found a bug that no unit test could: the first drag of
  a corner missed, because a line of text moved the map.

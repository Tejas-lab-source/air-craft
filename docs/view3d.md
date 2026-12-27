# 3D view and replay

**Code:** `frontend/src/view3d/`, `frontend/src/store/clock.ts`, `replay.ts`, `orientation.ts`

## What it is and why

The map shows where the jets are. The 3D view shows how they fly: bank, climb, control surfaces,
afterburner. A replay shows a recorded race on the same page, with the same map, panels and cameras.
The page still calculates no physics. It only draws what the server sent or recorded.

## One moment for everybody

```mermaid
flowchart LR
  L["Live snapshots"] --> C["clock.ts: one moment per frame"]
  R["Recording"] --> C
  S["Setup"] --> C
  C --> M["Map"]
  C --> D["3D view"]
  C --> P["Panels, 10 times a second"]
```

One loop works out one moment in every frame, and the map and the 3D view both draw it. They cannot
show different times. Between two snapshots, the moment is blended. The attitude is blended as one
turn in space (a quaternion), not as three separate angles. So 359° to 1° goes over north, and a
full roll stays smooth.

**Example.** You click the event "A reached waypoint 3" in a replay. The time becomes 9:19.8. The
next frame finds the two snapshots around it by halving the list, and everything draws that state.
The whole recording is in memory, so a jump needs no loading.

## Cameras and keys

| Key | Camera | What it does |
|---|---|---|
| 1 | Cockpit | From the pilot's head, with heading, height, speed, climb, bank, G and fuel |
| 2 | Chase | From behind. It does not bank, so you can see the jet's bank |
| 3 | Side | From the right |
| 4 | Tower | From a mast in the sea near the next waypoint, through a telescope |
| 5 | Fly-by | Stands still, lets the jet pass, then moves to the next place |
| 6 | Free | Drag to turn, wheel to zoom |
| F | | Follow the other jet |
| Space | | Play or pause a replay |
| ← → on the timeline | | 5 seconds back or forward |

## Good to know

- **The jet is our own simple design**, 15 m long, without real markings. The blue or orange tips
  only tell A from B. It is never drawn larger than it is. Too far away to be seen, it gets a small
  marker with its distance.
- **Surfaces and flame come from the server.** `surfaces` is new in the snapshot. Positive means:
  rolls right, raises the nose, turns the nose right. JSBSim's own signs were measured and stay in
  the engine module. Recordings from before have no surfaces, so theirs stay straight.
- **Precision:** the followed jet stays at 0, 0, 0 and the world moves around it.
- **North** is up to half a degree off in a flat world far from the centre. The view corrects this,
  so the nose points where the jet flies.
- **Coast:** the presets lie more than 300 km from any coast, and haze hides it. Move the battle area
  near a coast to see it.
- **Fuel after a reload:** the server sends the fuel of all finished legs when a page connects.

## Settings

"View settings" has high or low quality, the pictures per second, and a button to close the 3D view.
Low quality draws fewer pixels, simpler waves and rougher edges.

**The speed on the owner's laptop is not measured yet.** The target is 60 pictures per second at 1080p
(PROJECT.md section 20). This was built on a computer without a graphics card, so its numbers say nothing.

## Memory

A graphics card does not free memory by itself, so every model gives back what it used. Measured in
a real browser, opening and closing the 3D view 60 times:

| Openings | Memory | Page elements | Listeners |
|---|---|---|---|
| 0 | 14.4 MB | 422 | 319 |
| 15 | 17.2 MB | 422 | 319 |
| 30 | 17.8 MB | 422 | 319 |
| 45 | 18.1 MB | 422 | 319 |
| 60 | 18.3 MB | 422 | 319 |

Memory rises at first and then flattens out. The first measurement did find a leak: 0.3 MB each time,
without end. It came from Vite's development mode, whose hot-reload helper never forgets a closed
view. So `start.cmd` now builds the finished page and shows that. `npm run dev` still has the leak,
which only matters to a developer.

## Choices that differ from the plan

**drei is not used** (section 5 lists it). Three.js itself has the mouse camera, and drei's text and
light helpers load files from the internet, while this page works offline.

## How it is tested

- `view3d.test.ts`: attitude, blending over north and through a full roll, map and 3D position, nose
  along the flown way, direction of every surface, cameras, labels, memory given back.
- `replay.test.ts`: at every recorded time the replay equals the recording; clock, jumps, trails.
- Backend: surface signs against the real motion, and the fuel totals for a late page.
- With a real recording: in level flight the heading matches the flown track to 0.003° on average
  and 0.14° at worst.

# Air-Craft: project specification

This file is the single source of truth for the project. It says what to build, how each part works, in what order to build it, and how to prove that each part works.

- **Owner:** Tejas
- **Repository:** `air-craft`
- **Status:** milestones 0 to 11 done, milestone 12 part A done, its corrections in review. See [section 24](#24-progress-log) for live progress.
- **Written:** 27 December 2026

**How to read the labels**

| Label | Meaning |
|---|---|
| **MUST** | A fixed rule. Do not break it without the owner's approval |
| **VERIFIED** | Measured by running JSBSim 1.3.3 with its bundled F-16 before this file was written |
| **START VALUE** | A sensible first number, kept in a config file and expected to be tuned |
| **DEFAULT** | A choice made so work can begin. The owner may change it |

---

## Contents

1. [What we are building](#1-what-we-are-building)
2. [Scope](#2-scope)
3. [Golden rules](#3-golden-rules)
4. [Architecture](#4-architecture)
5. [Technology](#5-technology)
6. [Repository layout](#6-repository-layout)
7. [Units, coordinates and signs](#7-units-coordinates-and-signs)
8. [JSON contracts](#8-json-contracts)
9. [JSBSim engine](#9-jsbsim-engine)
10. [Flight Controller](#10-flight-controller)
11. [Scenarios](#11-scenarios)
12. [Radar, ship support and jamming](#12-radar-ship-support-and-jamming)
13. [Observation, action and pilots](#13-observation-action-and-pilots)
14. [Reward](#14-reward)
15. [Training](#15-training)
16. [Evaluation and model registry](#16-evaluation-and-model-registry)
17. [Simulation loop, recorder and storage](#17-simulation-loop-recorder-and-storage)
18. [API and WebSocket](#18-api-and-websocket)
19. [Frontend: the four pages](#19-frontend-the-four-pages)
20. [Failures and performance](#20-failures-and-performance)
21. [Testing](#21-testing)
22. [Build plan](#22-build-plan)
23. [Working rules for Claude Code](#23-working-rules-for-claude-code)
24. [Progress log](#24-progress-log)
25. [Open decisions](#25-open-decisions)
26. [Glossary](#26-glossary)
27. [Appendix: tested Flight Controller prototype](#27-appendix-tested-flight-controller-prototype)

---

## 1. What we are building

A full-stack 3D aircraft simulation platform. It looks like a flight game and works as an engineering tool.

- **JSBSim** calculates every aircraft movement with real flight physics.
- **Python** runs the simulation, scenarios, radar, AI pilots and training.
- **React and Three.js** show the result and take user input.

Two F-16s share one airspace over the Bay of Bengal. Each has its own pilot: a trained AI model, a rule-based pilot or a human. They compete at flying tasks, starting with a waypoint race. The platform studies how flying skill, fuel use and sensor information affect the result.

**Main uses**

1. Set up a scenario, watch it live in 2D and 3D, and replay it.
2. Fly a jet yourself against a trained model.
3. Train new models, compare them and prove which one is better.
4. Discover efficient manoeuvres, such as the turn that uses the least fuel.

---

## 2. Scope

**In scope:** flight physics, flight control, sensing with uncertainty, scenario editing, reinforcement learning for flying tasks, evaluation, visualization and replay.

**Out of scope (MUST):** weapons, targeting, combat tactics, combat manoeuvres, and rewards for defeating, tracking or pursuing another aircraft. Radar contacts are used for awareness and safe separation only.

**Allowed tasks**

| Task | Winner |
|---|---|
| Hold height, heading and speed | Smallest error |
| Waypoint race (first match type) | First to finish its course |
| Fuel-efficiency flight | Most fuel left after finishing |
| Search and rescue (later) | Most lost boats found |

---

## 3. Golden rules

All of these are **MUST**.

1. **JSBSim is the only source of aircraft motion.** Nothing else may set position, attitude, speed or fuel after a run starts.
2. **The backend owns the state.** The frontend only draws it and sends input. It calculates no physics, radar, reward or AI decisions.
3. **The backend works with no frontend.** Every feature runs from the command line first.
4. **Scenarios are data.** The six presets are JSON files that share one engine.
5. **Each pilot sees only its own observation.** No pilot may read the true world state.
6. **Hidden data never leaves the server.** Filter in the backend, never in the browser.
7. **Same inputs, same result.** A run with the same scenario, pilots, seed and code version must repeat exactly on the same machine.
8. **One place for units.** Only `simulation/jsbsim_engine.py` and its helper `simulation/units.py` know about feet and pounds. Nothing else may import `units.py`.
9. **Training, validation and test scenarios stay separate.**
10. **High reward is not proof.** A model is accepted only by the evaluation in section 16.
11. **The LLM is optional** and never flies, controls or sits inside the simulation loop.
12. **No feature is "done" without a passing test.**

---

## 4. Architecture

```mermaid
flowchart TB
  subgraph FE["Browser: shows state, sends input"]
    P1["Page 1: Landing"]
    P2["Page 2: Simulate and replay"]
    P3["Page 3: Play"]
    P4["Page 4: Models and training"]
  end
  subgraph API["API server process: never runs physics"]
    REST["REST routes and input checks"]
    WS["WebSocket and view filter"]
    MGR["Run manager and job manager"]
  end
  subgraph SIM["Simulation process: one per run"]
    OA["Observation A"] --> PA["Pilot A"] --> CA["Controller A"] --> JA["JSBSim F-16 A"]
    OB["Observation B"] --> PB["Pilot B"] --> CB["Controller B"] --> JB["JSBSim F-16 B"]
    JA --> W["True world state"]
    JB --> W
    W --> R["Jet radars"]
    W --> C["Radar support ship"]
    R --> N["Sensor errors and jamming"]
    C --> N
    N --> OA
    N --> OB
    W --> E["Events and fuel totals"]
    E --> REC["Recorder"]
  end
  subgraph TRN["Training process: own copy of the same loop"]
    ENV["Training environment"] --> RW["Reward"] --> PPO["PPO"] --> CK["Checkpoints"] --> EV["Evaluation"]
  end
  subgraph ST["Storage"]
    F[("Scenarios, recordings, models")]
  end
  FE <--> REST
  FE <--> WS
  REST --> MGR
  MGR --> SIM
  MGR --> TRN
  E --> WS
  REC --> F
  EV --> F
```

### Three kinds of process

| Process | Job | Why separate |
|---|---|---|
| API server | Requests, WebSocket, starting and stopping work | Physics would block every connection |
| Simulation | Runs one scenario from start to end | A crash affects only that run |
| Training | Runs many simulation copies at full speed | Must not disturb a live run |

All three import the same `simulation` package. There is one implementation of the physics loop.

### One simulation step (120 per second)

1. Read the latest checked command.
2. If a pilot decision is due (every 12th step), build its observation and ask for a new target.
3. The Flight Controller turns the target and current state into stick, rudder and throttle.
4. JSBSim advances each aircraft by 1/120 s.
5. Update radar, events and fuel totals.
6. If a snapshot is due, record it and send it.

---

## 5. Technology

| Area | Choice |
|---|---|
| Language (backend) | Python 3.12 |
| Physics | `jsbsim` 1.3.3 (pin this exact version) |
| API | FastAPI, Uvicorn, Pydantic v2 |
| RL | Gymnasium, Stable-Baselines3 (PPO), PyTorch CPU build |
| Tests and quality | pytest, ruff, mypy |
| Frontend | React 19, TypeScript, Vite |
| 3D | Three.js, React Three Fiber 9 |
| 2D map | MapLibre GL JS |
| Shared state | Zustand |
| Page addresses | React Router |
| Storage | Files first; PostgreSQL + PostGIS later, only if needed |
| Local LLM (optional, last) | Ollama + Qwen3:4B |

**Rules**

- Pin exact versions in `backend/requirements.txt` and `frontend/package-lock.json`. Check compatibility when pinning; do not guess version numbers.
- React Three Fiber limits which React versions it accepts. Check its peer dependencies before upgrading React.
- The code **MUST** run on Windows (the owner's laptop) and Linux (Claude Code's cloud machine and CI). Use `pathlib`, never hard-coded slashes.
- Python on Windows starts each new process with a fresh interpreter. Keep process start code under `if __name__ == "__main__":` and pass only plain data, such as dictionaries, to new processes.

**Owner's laptop:** AMD Ryzen 5 5600H, 16 GB RAM, NVIDIA RTX 2050 with 4 GB VRAM. Run one heavy job at a time: training or 3D play.

---

## 6. Repository layout

Create folders only when a milestone needs them.

```
air-craft/
├── PROJECT.md                  this file
├── CLAUDE.md                   short working rules, points here
├── README.md                   how to install and run
├── backend/
│   ├── requirements.txt
│   ├── pyproject.toml          ruff, mypy, pytest settings
│   ├── aircraft/               the Python package
│   │   ├── contracts/          Pydantic models for every JSON message
│   │   ├── simulation/
│   │   │   ├── jsbsim_engine.py    only file that touches JSBSim names
│   │   │   ├── units.py            feet and pounds, only for the engine
│   │   │   ├── geo.py              distance, bearing, local metres
│   │   │   ├── world.py            both aircraft, ships, clock
│   │   │   ├── runner.py           the loop
│   │   │   ├── live.py             a live run in its own process
│   │   │   ├── children.py         starts and ends processes
│   │   │   └── events.py           waypoints, limits, fuel totals
│   │   ├── control/flight_controller.py
│   │   ├── sensors/            radar.py, carrier.py, errors.py
│   │   ├── scenarios/          loader.py, validator.py, generator.py
│   │   ├── pilots/             base.py, rules.py, model.py, human.py
│   │   ├── rl/                 observation.py, action.py, reward.py, tasks.py, episode.py, env.py, jobs.py, train.py
│   │   ├── evaluation/         score.py, evaluate.py, compare.py, comparison.py, registry.py, report.py
│   │   ├── recording/          recorder.py, reader.py, plot.py
│   │   ├── api/                main.py, routes/, live.py, view_filter.py, managers.py
│   │   ├── storage/            the only module that builds paths of data files
│   │   ├── llm_assistant/      optional, last milestone
│   │   └── cli.py              run, replay, train, evaluate
│   └── tests/
├── frontend/
│   └── src/
│       ├── pages/              Home, Simulate, Play, Spectate, Train
│       ├── home/               the picture of the start page
│       ├── play/               start screen, keys, gamepad, radar
│       ├── train/              models, comparison, trainings, charts
│       ├── map2d/              MapLibre map, radar shapes, editing
│       ├── view3d/             scene, aircraft, cameras, labels
│       ├── panels/             setup, pilots, live values, events, replay
│       ├── services/           api.ts, live.ts, race.ts
│       ├── store/              live state, replay, blending between snapshots
│       └── types/              generated from the backend contracts
├── config/
│   ├── controller.f16.json     gains and limits
│   ├── reward.waypoint.v1.json, v2 and v3
│   ├── reward.hold.v2.json
│   ├── training.default.json, training.stages.v1.json, training.options.v1.json
│   └── sensors, events, rules pilot, generator, keyboard, safe turns
├── scenarios/                  presets/ with the six JSON files, and quick_race.json
├── data/                       git-ignored: recordings, models, training logs
└── docs/                       one short page per finished module
```

---

## 7. Units, coordinates and signs

**Units everywhere outside `jsbsim_engine.py` (MUST):** metres, m/s, kg, seconds, degrees. Angular rates are rad/s. Name fields with their unit: `alt_m`, `fuel_kg`.

| Item | Convention |
|---|---|
| Position | WGS84 latitude and longitude in degrees, altitude above sea level in metres |
| Heading | 0 to 360, 0 = north, 90 = east |
| Roll | Positive = right wing down |
| Pitch | Positive = nose up |
| Local frame | Metres east and north of a chosen origin, altitude as height |

**JSBSim signs (VERIFIED).** These are easy to get wrong.

| Property | Meaning |
|---|---|
| `fcs/elevator-cmd-norm` | **Negative = nose up.** The model limits it to -1 to +0.44 |
| `fcs/aileron-cmd-norm` | Positive = roll right |
| `fcs/rudder-cmd-norm` | A command of the opposite sign to `aero/beta-deg` reduces sideslip |
| `accelerations/Nz` | About **+0.99** in level flight, and higher when pulling up. Report `g = +Nz` |
| `fcs/throttle-cmd-norm` | 0 to 0.5 = normal power. **Above 0.5 = afterburner** |

---

## 8. JSON contracts

Pydantic models in `contracts/` are the source of truth. Generate the TypeScript types from the FastAPI OpenAPI schema; never write them by hand. Every stored file and every snapshot carries `version`. Reject unknown fields.

### 8.1 Scenario

```json
{
  "version": 1,
  "name": "Scenario 4: ship support with limited coverage (A)",
  "map": { "center": { "lat": 15.0, "lon": 88.0 }, "width_km": 400, "height_km": 300 },
  "environment": { "wind_mps": 0, "wind_from_deg": 0 },
  "time_limit_s": 1200,
  "aircraft": [
    {
      "id": "A", "label": "Indian aircraft", "model": "f16",
      "start": { "lat": 14.6, "lon": 87.2, "alt_m": 7000, "heading_deg": 90, "speed_mps": 250 },
      "fuel_kg": 3000,
      "radar": { "range_km": 120, "fov_deg": 120, "jammed": false }
    },
    {
      "id": "B", "label": "Pakistani aircraft", "model": "f16",
      "start": { "lat": 15.4, "lon": 88.8, "alt_m": 7000, "heading_deg": 270, "speed_mps": 250 },
      "fuel_kg": 3000,
      "radar": { "range_km": 120, "fov_deg": 120, "jammed": false }
    }
  ],
  "carriers": [
    { "id": "C1", "label": "Radar support ship", "supports": "A",
      "lat": 14.2, "lon": 86.8, "radar_km": 150, "datalink_km": 200 }
  ],
  "task": {
    "type": "waypoint_race",
    "capture_radius_m": 1000,
    "courses": {
      "A": [
        { "lat": 14.6, "lon": 87.6, "alt_m": 7000 },
        { "lat": 14.8, "lon": 88.0, "alt_m": 7500 },
        { "lat": 14.6, "lon": 88.4, "alt_m": 7000 },
        { "lat": 14.9, "lon": 88.8, "alt_m": 7500 },
        { "lat": 14.7, "lon": 89.2, "alt_m": 7000 }
      ],
      "B": [
        { "lat": 15.4, "lon": 88.4, "alt_m": 7000 },
        { "lat": 15.2, "lon": 88.0, "alt_m": 7500 },
        { "lat": 15.4, "lon": 87.6, "alt_m": 7000 },
        { "lat": 15.1, "lon": 87.2, "alt_m": 7500 },
        { "lat": 15.3022, "lon": 86.7957, "alt_m": 7000 }
      ]
    }
  }
}
```

Jet B's course is jet A's course rotated half a turn about the map centre. On the curved Earth that made it 521 m shorter, so B's last waypoint is moved outwards. Both courses are now 242.75 km long, equal to within 10 m. `radar_km: null` means no coverage limit.

**Validation**

| Check | Failure |
|---|---|
| Every aircraft, ship and waypoint is inside the map | Reject |
| `0 < fuel_kg <= 3162` (the model's two main tanks, VERIFIED) | Reject |
| `range_km > 0`, `1 <= fov_deg <= 360` | Reject |
| `supports` names an existing aircraft; each aircraft has at most one ship | Reject |
| Each aircraft has a course with at least one waypoint | Reject |
| Start altitude 1,000 to 12,000 m; start speed 150 to 350 m/s | Reject |
| Aircraft start at least 5 km apart | Reject |
| Each aircraft can trim for level flight at its start height, speed and fuel | Reject, naming the aircraft and its start conditions. JSBSim's trim search can also fail where the jet can fly (section 11) |
| Ship coverage reaches past the whole map | Warn: the limit has no effect |
| Waypoint closer than 8 km to the one before it | Warn: tighter than the jet can turn comfortably |

At 250 m/s and 60 degrees of bank, the turning radius is about 3.7 km. That is why waypoints need space.

### 8.2 Run request

```json
{
  "scenario_id": "preset_4",
  "seed": 42,
  "speed": 1.0,
  "pilots": {
    "A": { "type": "model", "model_id": "waypoint-0007" },
    "B": { "type": "rules" }
  }
}
```

`type` is `model`, `rules` or `human`. A run with a human is fixed at speed 1.

### 8.3 Snapshot (spectator view)

```json
{
  "type": "state", "version": 1, "seq": 375, "sim_time_s": 12.5,
  "aircraft": [
    {
      "id": "A",
      "lat": 14.6, "lon": 87.229, "alt_m": 7000.0,
      "heading_deg": 90.0, "pitch_deg": 1.7, "roll_deg": 0.0,
      "speed_mps": 250.0, "climb_mps": 0.0,
      "g": 1.0, "aoa_deg": 1.7, "sideslip_deg": 0.0,
      "throttle": 0.33, "afterburner": false,
      "fuel_kg": 2996.2, "fuel_flow_kgps": 0.31, "mass_kg": 10993,
      "target": { "alt_m": 7000, "heading_deg": 90, "speed_mps": 250 },
      "waypoint": 0,
      "contacts": [],
      "surfaces": { "aileron_deg": 0.0, "elevator_deg": 0.4, "rudder_deg": 0.0 },
      "input_seq": null
    }
  ]
}
```

`surfaces` is only for drawing. Positive rolls right, raises the nose, turns the nose right. It is `null` in older recordings. `input_seq` is the number of the newest command that the jet follows, when a person flies it. Page 3 measures its delay with it.

A contact:

```json
{ "id": "T1", "source": "carrier", "lat": 14.802, "lon": 87.975, "alt_m": 7050,
  "age_s": 0.5, "error_m": 400 }
```

`source` is `own` for the jet's own radar, or `carrier` for a support ship.

### 8.4 Commands (browser to server)

```json
{ "type": "control", "aircraft": "B", "input_seq": 812,
  "pitch": 0.2, "roll": -0.5, "yaw": 0.0, "throttle": 0.8 }
```

```json
{ "type": "assist", "aircraft": "B", "input_seq": 813,
  "bank_deg": 45, "climb_mps": 10, "speed_mps": 260 }
```

```json
{ "type": "pause" }
```

Also `resume`, `stop` and `set_speed` (0.5 to 8, for runs without a human). In `control`, `pitch` is positive for nose up; the server flips the sign for JSBSim. There is no message that sets a position.

### 8.5 Events and errors

```json
{ "type": "event", "sim_time_s": 95.2, "name": "waypoint_reached", "aircraft": "A", "waypoint": 1 }
```

Names: `waypoint_reached`, `course_finished`, `contact_found`, `contact_lost`, `carrier_link_lost`, `carrier_link_restored`, `too_close`, `fuel_low`, `fuel_empty`, `limit_exceeded`, `left_map`, `crashed`, `run_ended`.

A run ends for one of these reasons: `all_finished`, `crashed`, `collision`, `left_map`, `fuel_empty`, `time_limit`, `stopped` (somebody stopped it) or `simulation_error`.

### 8.6 Other messages of a live run

| `type` | To | Contents |
|---|---|---|
| `player_state` | Player | Own jet and own contacts only, instead of the snapshot in 8.3 |
| `status` | Everybody | State of the run, its speed, and whether it is slower than real time |
| `fuel` | Spectators | Fuel of every finished leg, on connecting and after every waypoint |

```json
{ "error": "invalid_scenario", "field": "aircraft[1].fuel_kg",
  "message": "Fuel must be more than 0 and at most 3162 kg" }
```

---

## 9. JSBSim engine

**File:** `simulation/jsbsim_engine.py`. **Purpose:** hide JSBSim behind a small metric interface.

```python
class AircraftEngine:
    def __init__(self, model: str, start: StartState, fuel_kg: float, dt: float = 1 / 120,
                 wind: Wind = CALM): ...
    def step(self, controls: Controls) -> AircraftState: ...
    @property
    def state(self) -> AircraftState: ...
```

`AircraftState` and `Controls` are frozen dataclasses in metric units. One `AircraftEngine` owns one `FGFDMExec`. Two aircraft are two engines stepped in the same loop.

### Start-up order (VERIFIED)

1. `FGFDMExec(None)` (uses the aircraft data installed with the package), then `set_debug_level(0)`
2. `load_model('f16')`, then `set_dt(1/120)`
3. Set `ic/h-sl-ft`, `ic/lat-geod-deg`, `ic/long-gc-deg`, then heading, wind and speed in exactly this order:
   1. `ic/psi-true-deg`
   2. `ic/vw-mag-fps`, the wind speed. JSBSim ignores a wind direction while this is 0
   3. `ic/vw-dir-deg`, where the wind blows **to**: `wind_from_deg + 180`
   4. `ic/vn-fps` and `ic/ve-fps`, the speed over the ground: airspeed along the heading plus the wind
   5. `ic/psi-true-deg` again, because step 4 turns the nose
4. Raise the gear: `gear/gear-cmd-norm = 0` and `gear/gear-pos-norm = 0`
5. Set fuel: half in `propulsion/tank[0]/contents-lbs`, half in `propulsion/tank[1]/contents-lbs`
6. `run_ic()`
7. `propulsion/set-running = -1` (all engines)
8. `simulation/do_simple_trim = 0`, then store the trimmed throttle as the controller's starting throttle

Do not set the airspeed with `ic/vt-fps`: with wind it gives a wrong airspeed or a sideways start. Without wind, both ways match to 12 digits. The prototype in section 27 has no wind, so it still uses `ic/vt-fps`.

If trim fails, raise a clear error that includes the start conditions.

### Properties to read

| State field | JSBSim property |
|---|---|
| Latitude, longitude | `position/lat-geod-deg`, `position/long-gc-deg` |
| Altitude | `position/h-sl-ft` |
| Speed, climb | `velocities/vt-fps`, `velocities/h-dot-fps` |
| Heading, pitch, roll | `attitude/psi-deg`, `attitude/theta-deg`, `attitude/phi-deg` |
| Body rates | `velocities/p-rad_sec`, `velocities/q-rad_sec`, `velocities/r-rad_sec` |
| Angle of attack, sideslip | `aero/alpha-deg`, `aero/beta-deg` |
| G | `accelerations/Nz` |
| Fuel, fuel flow | `propulsion/total-fuel-lbs`, `propulsion/engine/fuel-flow-rate-pps` |
| Mass, thrust | `inertia/weight-lbs`, `propulsion/engine/thrust-lbs` |

### Facts about the bundled F-16 (VERIFIED)

| Fact | Consequence |
|---|---|
| Default fuel is only 1,361 kg | Always set fuel from the scenario |
| Two main tanks hold 3,162 kg together | Upper limit for validation |
| It has fly-by-wire for roll, pitch and yaw, but no altitude, heading or speed autopilot | We build the autopilot (section 10) on top |
| Its yaw damper resists steady turns | About 1 to 2 degrees of sideslip remains in turns even with rudder |
| Level flight at 7,000 m and 250 m/s burns about 0.31 kg/s | Good sanity check for tests |
| Repeating a run gives identical results | Tests can compare exact values |
| Two jets with state reads took about 23 microseconds per step on one cloud machine and about 36 on another. **This value depends on the machine** | Physics is not the bottleneck |

**Realism.** The model was built from public reports and is an approximation. Compare climb, turn and fuel results with published data before making claims about the real aircraft.

**Licence.** JSBSim is LGPL 2.1. The bundled `f16.xml` is marked GPL. Load it from the installed package and do not copy it into this repository. Check the licence terms before distributing a packaged app.

---

## 10. Flight Controller

**File:** `control/flight_controller.py`. **Purpose:** turn a target into stick, rudder and throttle, 120 times a second.

| | |
|---|---|
| **Input** | `Target(alt_m, heading_deg, speed_mps)` or, for assisted human flying, `Target(bank_deg, climb_mps, speed_mps)`; and the current `AircraftState` |
| **Output** | `Controls(aileron, elevator, rudder, throttle)` and a list of limits applied |
| **Never** | Reads radar, waypoints or the other aircraft |

### How it works

1. **Check and limit** the target to the envelope below.
2. **Heading to bank:** `bank = khdg * shortest heading error`, limited, then changed at no more than 30 deg/s. **Bank protection:** the limit shrinks from 60 degrees to 20 as angle of attack rises from 9 to 20 degrees, so the jet can hold height when it is short of lift.
3. **Altitude to climb rate:** `climb = kalt * altitude error`, limited, then changed at no more than 8 m/s per second.
4. **Bank to aileron:** PI on bank error, damped by roll rate.
5. **Climb rate to elevator:** PI on climb error, plus extra pull in turns (`1/cos(bank) - 1`), damped by pitch rate.
6. **Speed to throttle:** trimmed throttle plus PI on speed error.
7. **Sideslip to rudder:** proportional.
8. **Clamp** every output. Integrators have limits and stop growing when the output is saturated.

### Gains and limits

`config/controller.f16.json`

```json
{
  "version": 1,

  "khdg": 3.0, "bank_max_deg": 60, "bank_rate_dps": 30,
  "protect_start_aoa_deg": 9, "protect_full_aoa_deg": 20, "protect_bank_deg": 20,
  "kr": 0.02, "kir": 0.003, "kp": 0.1, "roll_i_limit": 0.2,

  "kalt": 0.15, "climb_max_mps": 50, "climb_accel_mps2": 8,
  "kvs": 0.03, "kivs": 0.007, "kq": 0.3, "pitch_i_limit": 0.4,
  "turn_pull": 0.12, "turn_pull_bank_max_deg": 70, "elevator_max": 0.44,

  "kv": 0.05, "kiv": 0.01, "throttle_max": 1.0,
  "kbeta": 0.5,

  "dry_throttle_max": 0.5, "dry_slow_start_mps": 2, "dry_slow_full_mps": 10,

  "alt_min_m": 1000, "alt_max_m": 12000,
  "speed_min_mps": 150, "speed_max_mps": 350
}
```

`kivs` was 0.02 in the first design. That made the jet bob up and down for ever when heavy, high and slow, so milestone 2 lowered it. `docs/flight_controller.md` explains every value.

### Measured results (VERIFIED)

Start: 7,000 m, 250 m/s, heading 90. These are the prototype's results. The finished controller settles within 1 second of them; a left turn moves 8.5 m from its height.

| Change | Time to settle | Notes |
|---|---|---|
| Hold level for 150 s | 0 s | No visible drift |
| +1,000 m | 35 s to within 20 m | About 1 m overshoot; uses afterburner briefly |
| -1,000 m | 35 s to within 20 m | Speed varied by 3 m/s |
| 90 degree turn | 49 s to within 1 degree | Height stayed within 8 m |
| +30 m/s | 10 s to within 2 m/s | Uses afterburner |
| All three together | 53 s | Up to 4 g and 3.3 degrees of sideslip for a moment |

### Envelope

| Quantity | Limit |
|---|---|
| Target altitude | 1,000 to 12,000 m |
| Target speed | 150 to 350 m/s |
| Bank | 60 degrees |
| Climb rate | 50 m/s |

Raise `limit_exceeded` above 9 g or 25 degrees angle of attack.

### Safe range for turns

Speeds at which a 90 degree turn, left or right, stays within 20 m of its height with 500 or 3,000 kg of fuel. Measured in milestone 2 on a grid of 10 to 30 m/s.

| Altitude | Safe speed |
|---|---|
| 1,000 and 3,000 m | 170 to 350 m/s |
| 5,000 m | 180 to 350 m/s |
| 7,000 m | 190 to 350 m/s |
| 9,000 m | 200 to 350 m/s |
| 10,000 m | 210 to 260 m/s, and from 320 |
| 11,000 m | 210 to 240 m/s, and from 320 |
| 12,000 m | 220 to 240 m/s, and 350 |

Outside this range the error was at most 37 m, and the jet returned to its height. A start at 12,000 m, 150 m/s and 3,000 kg can fail to trim, although the jet can fly there (section 11).

### Afterburner setting

With afterburner off, throttle is capped at 0.5 and the climb-rate target is reduced if speed falls. Test races showed fuel use of 140 to 370 kg over the same distance, mostly because of afterburner, so this setting matters.

A working prototype is in [section 27](#27-appendix-tested-flight-controller-prototype). Rewrite it cleanly; keep its behaviour.

---

## 11. Scenarios

**Files:** `scenarios/loader.py`, `validator.py`, `generator.py`. The loader reads JSON, the validator applies section 8.1, and the runner builds the world from the result.

The validator also asks the JSBSim engine to trim each aircraft at its start conditions, and rejects the scenario with a clear error if it cannot. Being inside the height and speed limits is not enough. For example, 12,000 m at 150 m/s with 3,000 kg of fuel fails when flying east. The jet can fly there: it trims at 140 m/s, and at 150 m/s when flying west. JSBSim's trim search gets stuck when the answer is almost exactly 15.0 degrees angle of attack. The start is still rejected, because the run could not begin; a small change of speed or fuel avoids it.

### The six presets

All use the geometry in section 8.1, with an own-radar range of 120 km for both jets. Presets 1 and 6 therefore differ only by jamming, which halves the range to 60 km. "Ship support" means extra radar information sent by a support ship.

| # | Ship support for | Ship coverage | Jamming |
|---|---|---|---|
| 1 | Nobody | - | Off |
| 2 | Aircraft A | No limit | Off |
| 3 | Aircraft B | No limit | Off |
| 4 | Aircraft A | 150 km, data link 200 km | Off |
| 5 | Aircraft B | 150 km, data link 200 km | Off |
| 6 | Nobody | - | Both aircraft |

- A is labelled "Indian aircraft" and B "Pakistani aircraft". Labels are display text only and never affect the simulation.
- In presets 2 and 3, `radar_km` and `datalink_km` are both `null`.
- Ship for A: 14.2 N, 86.8 E. Ship for B: 15.8 N, 89.2 E. Label both "Radar support ship".
- In preset 4, jet A flies out of data-link range and jet B flies into ship coverage, so both limits really occur.
- Every value can be edited and saved as a new scenario. Presets are read-only.

`quick_race` is a seventh built-in scenario, also read-only. It is made for page 3: about 4 minutes, with both jets side by side.

### Scenario generator (for training)

Given a seed, it creates a valid scenario with random start height, heading, speed, fuel, wind and course. **START VALUE** ranges: altitude 5,000 to 9,000 m, speed 220 to 280 m/s, fuel 1,500 to 3,000 kg, wind 0 to 20 m/s, legs of 15 to 25 km, turns up to 60 degrees. The same seed always gives the same scenario.

---

## 12. Radar, ship support and jamming

**Folder:** `sensors/`. JSBSim knows nothing about radar, so this is our own model. It reads the true world state and produces contacts for each aircraft.

### Detection

| Source | All conditions required |
|---|---|
| Own radar | Distance within `range_km`, **and** the target is inside the forward cone of `fov_deg` around the nose |
| Ship radar | Target within the ship's `radar_km`, **and** the supported aircraft within `datalink_km` of the ship |

In JSON fields and code, the ship is called `carrier`.

The ship has two limits because support can fail in two ways: the target leaves the ship's view, or the supported aircraft flies too far away to receive the data.

### Sensor quality (START VALUES)

| | Own radar | Ship radar |
|---|---|---|
| Update every | 1 s | 2 s |
| Delay | 0 s | 0.5 s |
| Position error (1 standard deviation) | 100 m | 400 m |
| Contact dropped when not updated for | 10 s | 10 s |

Ship support is **not** perfect knowledge. It has error and delay like any sensor.

### Jamming (START VALUES)

This is a simple reliability model: range x 0.5, position error x 5, and a 30% chance that an update is missed.

### Rules

- Use one seeded random generator per run, passed in explicitly. Never use the global random state.
- Keep own-radar and ship contacts in separate slots.
- Contacts carry `source`, `age_s` and `error_m`, so pilots can judge how far to trust them.

---

## 13. Observation, action and pilots

### 13.1 Pilot interface

```python
class Pilot(Protocol):
    def reset(self, seed: int) -> None: ...
    def decide(self, observation: Observation) -> Target | AssistTarget | Controls: ...
```

Every pilot decides 10 times a second (every 12 physics steps) and receives the same `Observation`. The rules pilot and models return a `Target`. Only a person returns the others: `AssistTarget` (bank, climb rate and speed) in assisted mode, and `Controls` (the stick itself) in direct mode.

| Pilot | How it decides |
|---|---|
| `RulesPilot` | If/else: fly towards the next waypoint at its height and at the target speed; if a contact is close, change height by 500 m to keep clear |
| `ModelPilot` | A trained network, weights frozen, deterministic output |
| `HumanPilot` | Latest browser command. If nothing arrives for 0.5 s, level the wings |

### 13.2 Observation vector, version 1

42 numbers, each clipped to -1 to 1. The size **MUST** be the same in every scenario. Directions are relative to the aircraft's nose, so the skill learned works in any part of the map.

| Index | Value | Scale |
|---|---|---|
| 0 | Altitude | / 10,000 m |
| 1 | Speed | / 300 m/s |
| 2 | Climb rate | / 100 m/s |
| 3 | sin(pitch) | |
| 4, 5 | sin(roll), cos(roll) | |
| 6, 7, 8 | Roll, pitch and yaw rate | / 2, / 1, / 1 rad/s |
| 9 | Angle of attack | / 25 degrees |
| 10 | Sideslip | / 10 degrees |
| 11 | g - 1 | / 8 |
| 12 | Fuel | / 3,162 kg |
| 13 | Throttle | 0 to 1 |
| 14, 15 | sin, cos of the direction to the goal | |
| 16 | Distance to the goal | / 50 km |
| 17 | Height difference to the goal | / 1,000 m |
| 18 | Target speed minus speed | / 50 m/s |
| 19 | Share of waypoints left | 0 to 1 |
| 20, 21 | sin, cos of the turn needed at the next waypoint | |
| 22, 23, 24 | Previous action | |
| 25 | Distance to the nearest map edge | / 50 km |
| 26 to 33 | Own-radar contact | see below |
| 34 to 41 | Ship contact | see below |

**Each contact uses 8 numbers:** available (1 or 0), sin and cos of its direction, distance / 200 km, height difference / 5,000 m, closing speed / 600 m/s, age / 10 s, error / 2,000 m. When it is not available, all 8 are 0.

- For the hold task, index 14 and 15 use the heading error and index 16 is 1.
- The observation has a version number. A model stores the version it was trained with and can only be used with that version.
- Changing the inputs means training a new model.

### 13.3 Action, version 1: continuous

Three numbers from -1 to 1, applied to the current state:

| Output | Meaning |
|---|---|
| 0 | Target altitude = current altitude + 1,000 m x value |
| 1 | Target heading = current heading + 30 degrees x value |
| 2 | Target speed = current speed + 50 m/s x value |

The target is limited to the envelope and held until the next decision.

**Later, version 2:** bank, climb rate and speed. It gives the AI more freedom to find new manoeuvres.

---

## 14. Reward

**File:** `rl/reward.py`. It returns the total **and** every part, and all parts are logged. Values live in `config/`, never in code.

### 14.1 Waypoint task, version 1

Added at every decision (0.1 s):

| Part | Points |
|---|---|
| Progress | +1 per km closer to the waypoint in 3D; minus if farther |
| Fuel | -0.1 per kg burned |
| Time | -0.005 |
| Smoothness | -0.005 x the sum of squared changes in the 3 actions |
| Limits | -0.05 while above 9 g or 25 degrees angle of attack |
| Separation (two aircraft only) | -0.05 while closer than 1 km to the other aircraft |

Added once:

| Event | Points | Episode |
|---|---|---|
| Waypoint reached (within 1,000 m in 3D) | +10 | Continues |
| Course finished | 0 extra | Ends (terminated) |
| Crash, collision (within 50 m), left the map, or no fuel | -100 | Ends (terminated) |
| Time limit | 0 | Ends (**truncated**, not terminated) |

After a waypoint is reached, reset the progress distance to the next waypoint. Otherwise the jump in distance creates a false penalty.

Ship support and radar give no points. They help only if the pilot uses the information well.

### 14.2 What a good score looks like

**The baseline to beat** was measured in milestone 5: the rules pilot **with afterburner off**, on the 100 validation seeds, with wind.

| | Afterburner off (**to beat**) | Afterburner allowed |
|---|---|---|
| Courses finished | 100 of 100 | 100 of 100 |
| Waypoints reached | 500 of 500 | 500 of 500 |
| Crashes | 0 | 0 |
| Mean time | 397.6 s | 397.5 s |
| Mean fuel | 139.0 kg | 152.2 kg |
| **Mean reward** (spread) | **113.7** (4.9) | 112.4 (5.3) |

This was the first baseline. Since milestone 7 the baseline to beat is the **tuned rules pilot** below, always **on the same courses**. The result of every seed is in `docs/baseline_rules_pilot.json`. Random actions score -341 on the same courses.

**Speed is free.** In a race, pilots choose their own speed. The goal speed is only a hint, so ignoring it is not a fault.

**The tuned rules pilot** is the rules pilot at the single speed that scores best on training seeds, with afterburner off. Its score on the validation seeds is the baseline to beat, because a pilot that is free to choose its speed must be compared with the best simple choice of speed.

| Validation seeds, afterburner off, reward version 2 | Tuned rules pilot, 255 m/s (**to beat**) | Normal rules pilot |
|---|---|---|
| Mean reward (spread) | **114.2** (5.0) | 113.5 (4.9) |
| Courses finished, crashes | 100 of 100, 0 | 100 of 100, 0 |
| Mean time | 391.4 s | 397.6 s |
| Mean fuel | 134.2 kg | 139.0 kg |

Reward version 2 is version 1 with a smoothness penalty of -0.05 instead of -0.005, to stop a flickering throttle.

**Reward version 3 judges all models since milestone 11.** It counts honest fuel, which is what the thrust really needs, because JSBSim gives free fuel for pumping the throttle (`docs/fuel_loophole.md`). The tuned rules pilot scores **114.1** with it on the validation seeds.

**Own versions.** Changed values from page 4 become a new version with a name. Their numbers begin at 101, and they are kept in `data/rewards`. No version is ever changed.

The older prototype result, for comparison only. **It is provisional:** its course seeds were not saved, so it cannot be repeated.

The rule-based prototype flew 10 random courses of 5 waypoints, 20 km apart, at 250 m/s with no wind:

| | Result |
|---|---|
| Waypoints reached | 5 of 5 in all 10 flights |
| Time | 398 to 403 s |
| Fuel | 140 to 372 kg |
| **Total reward** | **91 to 115** |

The wide fuel range shows where an AI can win: planning climbs and turns so that afterburner is rarely needed.

### 14.3 Hold task, version 2

Per decision, up to +1. For each error `e`:

```
q(e) = 0.5 * exp(-(e / narrow)^2) + 0.5 * exp(-abs(e) / wide)
```

| Error | Weight | Narrow | Wide |
|---|---|---|---|
| Height | 0.4 | 100 m | 1,000 m |
| Heading | 0.4 | 5 degrees | 60 degrees |
| Speed | 0.2 | 10 m/s | 50 m/s |

The wide part shows the way from far away, and the narrow part rewards precision. Version 1 had only the narrow part, so far from the target it gave almost no signal.

Use the same smoothness, limit and crash penalties.

### 14.4 Watch for reward tricks

The AI chases points, not intentions. Look at replays, not only charts. Examples to check for: flying slowly to save fuel, circling near a waypoint, or ending an episode early to avoid penalties. When a trick appears, change **one** reward value, save it as a new version and retrain.

---

## 15. Training

### 15.1 Environment

`rl/env.py` is a standard Gymnasium environment built from the same world, sensors and controller as live runs. One `env.step()` is one decision, which is 12 physics steps. It must pass Gymnasium's `check_env`.

The learning pilot flies aircraft A. In two-aircraft stages, B is flown by a frozen pilot: the rules pilot or a saved model.

### 15.2 Stages

| Stage | Task | Move on when, on validation scenarios |
|---|---|---|
| 1 | Hold height, heading and speed | At least 95% of the final 30 s within 50 m, 3 degrees and 5 m/s; no crashes |
| 2 | Waypoints, calm air | At least 95% of waypoints reached; no crashes |
| 3 | Waypoints with wind and varied fuel | As stage 2, and the average score is not lower than the tuned rules pilot's on the same seeds |
| 4 | Race with a second aircraft and all six presets | Accepted by section 16 |

Start each stage from the best model of the stage before. The observation size never changes, so weights carry over.

### 15.3 PPO start values

`config/training.default.json`

```json
{
  "algorithm": "ppo", "device": "cpu",
  "n_envs": 6, "n_steps": 2048, "batch_size": 512, "n_epochs": 10,
  "learning_rate": 0.0003, "gamma": 0.995, "gae_lambda": 0.95,
  "clip_range": 0.2, "ent_coef": 0.0, "vf_coef": 0.5, "max_grad_norm": 0.5,
  "policy_layers": [128, 128], "value_layers": [128, 128],
  "normalize_reward": true, "normalize_observation": false,
  "total_steps": 3000000, "checkpoint_every_steps": 100000, "validate_every_steps": 100000
}
```

- Four trainings used these settings, one of them with a lower learning rate. `docs/training_log.md` has the speed and the results.
- Use Stable-Baselines3 first. If learning fails, the environment is then the main suspect, not the PPO code. A hand-written PPO may come later as a learning exercise.
- Small networks usually train well on the CPU. Benchmark before using the GPU.
- Reward normalisation has its own statistics. Save and load them with the checkpoint.

### 15.4 Job control

Start, pause, resume and stop. Pausing saves a checkpoint and ends the process; resuming loads it. Write progress as one JSON line per update to `data/training/<job_id>/progress.jsonl`. The API reads that file, so training also works with no server running.

**Log at least:** steps, steps per second, mean reward, every reward part, episode length, crash rate, policy loss, value loss, entropy, approximate KL, clip fraction and explained variance.

---

## 16. Evaluation and model registry

### 16.1 Separate seeds (MUST)

| Set | Seeds | Used for |
|---|---|---|
| Training | 0 to 999,999 | Learning |
| Validation | 1,000,000 to 1,000,099 | Choosing checkpoints and tuning |
| Final test | 2,000,000 to 2,000,099 | Once per finished model, for the report |

Never tune anything using final-test results.

### 16.2 Metrics

Waypoints reached, course completion rate, time, fuel, crash rate, limit violations, control smoothness, closest distance to the other aircraft, and total reward. Report the mean, the spread and the worst case.

### 16.3 Accepting a model

Fly the candidate and the baseline on the **same** 100 scenarios. Accept it only if:

1. Its crash rate is not higher than the baseline's.
2. Its completion rate is not lower.
3. Its average score is higher, and the 95% bootstrap interval of the per-scenario difference is above zero.

The first baseline is the tuned rules pilot (section 14.2). Later, the best accepted model must also be beaten.

One reward version judges all models (section 14.2). When it changes, older evaluations do not count any more, and each model needs a new one.

### 16.4 Model registry

Each model is a folder, `data/models/<model_id>/`:

- `policy.zip` and `normalization.pkl`
- `model.json`: name, task, stage, parent model, observation, action and reward versions, training config, seeds, git commit, library versions, training steps, evaluation results and status (`candidate`, `accepted` or `rejected`)

Model files can run code when loaded. Load only files created by this project, and never add an upload feature for them.

---

## 17. Simulation loop, recorder and storage

### 17.1 Real time

Do not rely on sleeping exactly 8.33 ms. On each pass, work out how many steps are due from the clock, run them, then sleep briefly. If the loop falls more than 0.25 s behind, drop the backlog and report that the run is slower than real time. Training and command-line runs skip all waiting.

Simulated time comes from the step count, never from the wall clock.

### 17.2 Recorder

- Format: gzip-compressed JSON Lines, `data/recordings/<run_id>.jsonl.gz`
- First line: header with the full scenario, pilots, seed, versions and git commit
- Then: snapshots (30 per second) and events in time order
- Last line: result and totals, including fuel per waypoint leg

Fuel totals are added at every physics step, not from snapshots. A two-aircraft snapshot is about 1.07 kB, so 10 minutes is about 19 MB before compression. Compressed, a race of 16 minutes is about 1.6 MB.

A partly written recording from a crash must still open up to the last complete line.

### 17.3 Storage module

**`storage/` owns all data paths and ID checks (MUST).** It checks every ID against `^[A-Za-z0-9_-]{1,64}$` before it builds a path. Other modules may write files, but only to paths that they get from `storage/`. A test looks for paths that are built anywhere else. The only exception is a folder that the user names on the command line. This keeps a later move to PostgreSQL small and blocks path tricks.

---

## 18. API and WebSocket

### 18.1 REST

| Request | Purpose |
|---|---|
| `GET /api/health` | Status and versions |
| `GET /api/scenarios`, `GET /api/scenarios/{id}` | List, read |
| `POST /api/scenarios` | Validate and save |
| `POST /api/scenarios/validate` | Validate only; returns errors and warnings |
| `DELETE /api/scenarios/{id}` | Delete a saved scenario, never a preset |
| `POST /api/runs`, `GET /api/runs/{id}` | Start, read status |
| `GET /api/recordings`, `GET /api/recordings/{id}` | List, load |
| `GET /api/models`, `GET /api/models/{id}` | List, read |
| `GET /api/training-options` | Allowed settings with ranges, for the page 4 form |
| `POST /api/training-jobs`, `GET /api/training-jobs` | Start, list |
| `POST /api/training-jobs/{id}/pause`, `/resume`, `/stop` | Control |
| `POST /api/models/{id}/evaluate` | Start an evaluation |
| `POST /api/models/{id}/decide` | Accept or reject, as the evaluation says |
| `GET /api/training-jobs/{id}/progress` | Every progress line, for the curves |
| `GET`, `POST /api/rewards` | List reward versions, save changed values as a new one |
| `GET`, `POST /api/comparisons`, `GET /api/comparisons/{id}` | Compare pilots on the validation seeds |
| `GET /api/work` | How far the present evaluation or comparison is |

### 18.2 WebSocket

| Address | Sends | Accepts |
|---|---|---|
| `/api/runs/{id}/live?view=spectator` | `state`, 30 per second, and events, `status` and `fuel` | Pause, resume, stop, speed |
| `/api/runs/{id}/live?view=player&aircraft=B` | `player_state`, 60 per second, own events and `status` | Controls, pause, resume, stop |
| `/api/training-jobs/{id}/live` | Progress lines | Nothing |

### 18.3 Rules

- **View filter (MUST):** build the player message from an allowed list of fields. Do not delete fields from the full message, because a new field could then leak.
- Browsers cannot slow down incoming WebSocket messages. Keep only the newest unsent snapshot per connection and drop older ones. Never drop events.
- Use one API worker process. Several workers do not share memory, so a browser could reach one that does not know its run.
- Listen on `127.0.0.1` only, and allow only the frontend's own address in CORS. There is no login, so do not expose the server to a network.
- Limits: one live run and one training job at a time (**DEFAULT**). A second request gets a clear error.

---

## 19. Frontend: the four pages

### 19.1 Shared rules

- One store holds the latest state. The map, 3D view and panels all read from it, so they can never disagree.
- **Smooth movement:** keep a few recent snapshots and draw slightly in the past, blending between two known states. Start with a 67 ms delay on page 2 and 33 ms on page 3. Use shortest-angle or quaternion blending for rotation. Do not predict the future.
- **Fast updates:** change 3D objects inside `useFrame` through refs. Never put per-frame values in React state.
- Refresh number panels 10 times a second.
- **Precision:** convert latitude and longitude to metres from the map centre, and keep the followed jet near the origin. Graphics cards use 32-bit numbers, so Earth-centred coordinates make the jet shake.
- Draw height directly from altitude above a flat sea. Do not place objects on a plane that touches the Earth, because at 200 km from the centre that would be about 3 km wrong.
- Show clear loading, empty, error and disconnected states on every page.

### 19.2 Page 1: Landing (`/`)

A 3D jet over the sea, one short introduction and three buttons: Simulate, Play and Train. Recent recordings and accepted models below.

### 19.3 Page 2: Simulate and replay (`/simulate`)

| Area | Contents |
|---|---|
| Left | 2D map: jets with trails, ships, radar cones and circles, waypoints |
| Centre | 3D view of the chosen jet, with cockpit, chase, side, tower, fly-by and free cameras |
| Right sidebar | Trained models: name, task, score, status. Choose a pilot for each jet |
| Setup panel | Preset, map size, positions, heading, speed, fuel, radar range, ship position and radius, jamming, seed |
| Bottom | Run controls; for replays, a timeline and speed |

- Users can drag jets, ships and waypoints on the map, or type exact values. Both stay in step.
- Show validation errors beside the field that caused them.
- Lock the settings when a run starts, so each recording matches its scenario.
- Draw each radar's **true** coverage, and draw contacts differently from true positions.
- A live fuel panel shows flow, fuel left and fuel per waypoint leg.
- Replays use the same screen as live runs.

### 19.4 Page 3: Play (`/play`)

| Area | Contents |
|---|---|
| Left | The player's 3D view, flight data, and a small round radar at the bottom right |
| Right | Full 2D map for spectators |

- The two halves use two separate connections: player and spectator.
- Someone at the same screen can look across at the map, so add **Open map in second window** and a way to hide the right half.
- **Assisted mode** (keyboard, default): keys set the bank and climb rate, and the Flight Controller holds them. **Direct mode** (gamepad): the stick goes straight to the aircraft's fly-by-wire.
- The task is the waypoint race. Show both jets' progress to spectators only.

### 19.5 Page 4: Models and training (`/train`)

- **Models:** table with filters; detail page with inputs, settings, history and evaluation results; side-by-side comparison on the same scenarios.
- **New training:** choose a stage or task, starting model, scenarios, reward values and PPO settings. The form is built from `GET /api/training-options`, so new settings need no frontend change.
- **Live training:** progress, charts for the values that help to judge a training, and pause, resume and stop.
- Changing a model's inputs creates a new model. Say so in the form.
- Show a high-reward model as `candidate` until it passes evaluation.

---

## 20. Failures and performance

| Problem | Required behaviour |
|---|---|
| Browser slow | Drop old snapshots; the simulation is not affected |
| Connection lost, page 2 | The run continues; reconnect to the latest state |
| Connection lost, page 3 | The run pauses until the player returns |
| Invalid command | Ignore it and send an error |
| `run()` returns false, or any state value is not finite | End the run, keep the recording, report the last valid state |
| Simulation process dies | The API reports it and stays up |
| Training process dies | The job is marked failed; the last checkpoint can be resumed |
| API server stops | Child processes stop too |

**Targets to measure on the owner's laptop, not promises**

| Measure | Target |
|---|---|
| Live run with two aircraft | Real time with less than half of one CPU core |
| Command-line run | At least 20 times real time |
| 3D view | 60 frames per second at 1080p |
| Input to visible response, page 3 | Under 100 ms |

---

## 21. Testing

| Part | Key tests |
|---|---|
| Engine | Unit conversions; level flight for 60 s holds height within 5 m, flown with a level hold or the Flight Controller, not with fixed controls; fuel flow near 0.31 kg/s at 7,000 m and 250 m/s; same inputs give identical states |
| Fuel | Fuel lost equals the change in tank contents; mass falls by the same amount |
| Controller | Step tests in section 10, with settling times no more than 20% slower; left and right turns; outputs always within limits; no NaN |
| Geography | Distances and bearings against known values |
| Scenarios | All six presets load; every validation rule has a passing and a failing case |
| Radar | Contacts appear and vanish at the right range and angle; both ship limits; jamming; same seed gives the same contacts |
| Observation | Always 42 values, within -1 to 1, in all six presets; no true position of an undetected aircraft affects it |
| Reward | Hand-calculated cases for every part; no false penalty when the waypoint changes |
| Environment | Passes `check_env`; correct terminated and truncated flags |
| Rules pilot | Finishes at least 9 of 10 generated calm-air courses |
| Recorder | A replay equals the live snapshots; a cut-off file still opens |
| API | Bad input names the right field; the player view never contains an undetected aircraft |
| Processes | Start, stop and crash handling, on Windows and Linux |
| Frontend | Interpolation across heading 359 to 1; form validation; reconnect |

**The strongest leak test:** run the same scenario twice, moving an undetected aircraft in the second run. The other pilot's observation must be identical.

CI runs ruff, mypy, pytest and the frontend build on Linux and Windows for every pull request. Keep the normal test run under 3 minutes; mark longer ones `slow`.

---

## 22. Build plan

The backend comes first. Each milestone is one or more small pull requests. **Stop after each milestone and wait for the owner.**

| # | Build | Done when |
|---|---|---|
| **0** | Repository, `CLAUDE.md`, README, Python project, CI | A clean install and an empty test run pass on Windows and Linux |
| **1** | JSBSim engine, units, geography | `python -m aircraft.cli fly --seconds 60` prints a level flight with fuel; engine tests pass |
| **2** | Flight Controller and afterburner setting; it replaces the temporary `hold_level`, which is removed | Step tests pass; `hold_level` is gone; a command plots height, heading, speed and fuel for each step test |
| **3** | Contracts, scenarios, six presets, two aircraft in one world | All presets validate and run; a start that cannot trim is rejected with a clear error |
| **4** | Radar, ship support, jamming, observation | Sensor and leak tests pass |
| **5** | Rules pilot, events, recorder, command-line runs; save the course seeds and measure the section 14.2 baseline again | `cli run preset_4 --a rules --b rules --seed 42` finishes, records and repeats exactly |
| **6** | Reward, environment, training stages 1 and 2 | `check_env` passes; a stage 1 model passes its gate; results are reported honestly even if it fails |
| **7** | Evaluation, model registry, stage 3 | A candidate is compared with the rules pilot, and a report is saved |
| **8** | API, WebSocket, process management | A small test client starts a run and receives live state; view-filter tests pass |
| **9** | Page 2: simulate and replay | The owner can set up, watch and replay a run |
| **10** | Page 3: play | The owner can race the rules pilot and a model |
| **11** | Page 4: models and training | A model trained from the page can fly on pages 2 and 3 |
| **12** | Page 1, stage 4 training, polish | All pages work together on the owner's laptop |
| **13** | Optional: LLM assistant | It explains a training report; everything still works without Ollama |

Do not start a later milestone early. If a milestone shows that this design is wrong, stop, explain and propose a change to this file.

---

## 23. Working rules for Claude Code

### Before coding

1. Read this file, then `CLAUDE.md`, then the progress log.
2. Work only on the milestone the owner asked for.
3. State a short plan: files, main decisions, tests.

### While coding

- Write simple, readable code. Avoid abstractions with only one use.
- Use type hints on every function, and short docstrings that say why.
- Write tests with the code, not after it.
- Never invent results. Run the code and report real output. If something was not run, say so.
- Do not change golden rules, contracts or scope without approval.
- If a VERIFIED value here does not match what you measure, report both numbers. Do not hide the difference by loosening a test.
- Add a dependency only when needed, and explain why.
- Never commit secrets, `data/`, model files or `node_modules/`.
- Use branches named `m<number>-<topic>` and small commits with clear messages.

### After a milestone

1. Run all tests and checks.
2. Update the progress log.
3. Add one short page in `docs/` for each new module.
4. Open a pull request.
5. Explain it to the owner (below), then stop.

### How to explain things to the owner

The owner is a computer science student who wants to understand the project, not just receive code. Use simple English and short answers. For each new module, cover:

1. What it is and why we need it
2. What goes in, what happens, what comes out
3. One practical example
4. How to run it on Windows, and what he should see
5. How it is tested

When fixing a bug, find the cause first, explain it, then make the smallest reliable fix.

---

## 24. Progress log

Update this table in every pull request.

| Milestone | Status | Date | Notes |
|---|---|---|---|
| 0 | Done | 27 Dec 2026 | Python project, CLAUDE.md, README, CI on Windows and Linux |
| 1 | Done | 27 Dec 2026 | Engine, units, geography and `cli fly`. Measurements corrected sections 7, 8.1, 9, 11, 14.2 and 21, with the owner's approval; details in `docs/measurements.md` |
| 2 | Done | 27 Dec 2026 | Flight Controller, afterburner setting and `cli step-tests`; `hold_level` is gone. `kivs` changed from 0.02 to 0.007 with the owner's approval, and bank protection was added at the owner's request. Safe range in section 10, details in `docs/flight_controller.md` |
| 3 | Done | 27 Dec 2026 | Contracts, scenario rules, six presets, generator, two aircraft in one world, wind, `cli validate` and `cli run`. Sections 8.1, 8.3, 9, 10 and 11 were corrected with the owner's approval: the start-up order with wind, the reason one start fails to trim, and the contact source `own` |
| 4 | Done | 27 Dec 2026 | Own radar, ship radar, sensor errors, jamming, the 42-number observation and `cli sense`. Choices that sections 12 and 13 leave open are listed in `docs/sensors.md` |
| 5 | Done | 27 Dec 2026 | Rules pilot, events, race loop, recorder, replay and baseline. A pilot gets an `Observation` object with its own state, goal and contacts; the 42 numbers come from it. With the owner's approval, all presets have 120 km radars and courses of equal length. The baseline to beat is in section 14.2 |
| 6 | Done | 27 Dec 2026 | Reward (hold version 2), environment, PPO training with pause and resume, and the model pilot. Stage 1 and stage 2 pass their gates on the 100 validation seeds. `waypoint-1` is as good as the rules pilot, not better. All runs are in `docs/training_log.md` |
| 7 | Done | 27 Dec 2026 | Paired evaluation, model registry, reports and the tuned baseline. **The AI does not beat the tuned rules pilot:** `stage3-1` and `stage3-2` miss the stage 3 gate and are rejected. **Open:** JSBSim gives free fuel for pumping the throttle, and the AI uses it. Reward version 3 with honest fuel came with milestone 11 |
| 8 | Done | 27 Dec 2026 | REST, WebSocket, live runs in their own process, human pilot, view filter, `cli serve` and the test client `cli live`. Details in `docs/api.md`. **For the owner to approve:** the new end reason `stopped`, the messages `player_state` and `status`, and that `Pilot.decide` may also return an assist target or direct controls (sections 8 and 13.1 leave these open). The reward version 3 follow-up of milestone 7 was paused for this and came with milestone 11 |
| 9 | Done | 27 Dec 2026 | Frontend project, generated types, setup panel, 2D map and live runs on page 2, and `start.cmd`. Details in `docs/frontend.md`. Part B: 3D view with six cameras, replay with timeline, control surfaces in the snapshot and fuel totals for a page that connects. Details in `docs/view3d.md`. **Not measured yet:** the speed on the owner's laptop. Terra Draw and drei were not needed, and the owner approved leaving them out. The owner approved React Router |
| 10 | Done | 27 Dec 2026 | Page 3: start screen, assisted flying by keyboard, direct flying by gamepad, waypoint guide, round radar, spectator map with a second window, pause and result. New scenario `quick_race`, beside the six presets. Details in `docs/play.md`. **Key to picture:** about 62 ms at 60 pictures per second, but about 146 ms on the build machine in a normal window, which draws only 25 per second without a graphics card. **Not measured yet:** the owner's laptop, and a real gamepad |
| 11 | Done | 27 Dec 2026 | Page 4: model list, details with curves, comparison, new training, live training and evaluation. Reward version 3 (honest fuel) is in and judges all models now; with it `waypoint-1` scores 110.9 and the tuned rules pilot 114.1. Details in `docs/training_page.md` and `docs/fuel_loophole.md`. **Not done on purpose:** no full training with version 3; the owner starts it from the page |
| 12 | Part A done, corrections in review | 27 Dec 2026 | Page 1, one review of all pages, a new README, `docs/realism.md` and a full test of the whole journey in a real browser. Every VERIFIED value was measured again; the differences between this file and the code are listed in `docs/spec_check.md`. The owner decided about four of them: `storage/` owns all data paths, the word is "ship", drei and Terra Draw left section 5, and the step time depends on the machine. The owner approved the other 13 as well, and this file includes them. Also fixed: "Resume" and "Evaluate" were refused as busy for a moment after a training had paused or stopped. **Not started:** part B, stage 4 training with two jets. **Not measured yet:** the owner's laptop |
| 13 | Not started | | |

---

## 25. Open decisions

Use the default until the owner decides.

| Question | Default |
|---|---|
| Ship coverage in presets 2 and 3 | No limit, otherwise they repeat 4 and 5 |
| Ship support in preset 6 | None, so jamming is tested alone |
| What the AI controls | Height, heading and speed; bank and climb rate later |
| Storage | Files; PostgreSQL only when files become a problem |
| Page 3 spectator map | Beside the player, with a second-window button |
| Real terrain | Visual only; no landing or ground contact |
| 3D aircraft model | A simple generic jet at first; any downloaded model needs a suitable licence |

---

## 26. Glossary

| Term | Meaning |
|---|---|
| **Afterburner** | Extra thrust that burns far more fuel |
| **Angle of attack** | Angle between the nose and the direction the jet is really moving |
| **Bank** | How far the jet is tilted to one side |
| **Baseline** | The simple method that a new one must beat |
| **Checkpoint** | A saved copy of a model during training |
| **Fly-by-wire** | The jet's own computer that turns stick movement into safe surface movement |
| **Observation** | The numbers a pilot is allowed to see |
| **PID / PI control** | Correcting an error using its size, its history and how fast it changes |
| **PPO** | The learning algorithm that improves the AI in small, safe steps |
| **Ship support** | Extra radar information that a support ship sends to a jet. Its nickname is "god mode" |
| **Sideslip** | Flying slightly sideways |
| **Snapshot** | The state of the simulation at one moment |
| **Trim** | Settings that keep the jet flying level by itself |
| **Truncated** | An episode stopped by the time limit, not by success or failure |

---

## 27. Appendix: tested Flight Controller prototype

This is a prototype that was run against JSBSim 1.3.3. It proves that the signs, start-up order and gains work. Rewrite it with the interfaces above; do not copy it as final code.

**Known fault:** its climb integrator gain of 0.02 (`self.i_pitch`) makes the jet bob up and down without stopping when it is heavy and slow, for example at 9,000 m and 220 m/s with 3,000 kg of fuel. The finished controller uses 0.007 (`kivs` in section 10). The prototype is left as it was tested.

```python
import math
import jsbsim

FT, LB, DT = 0.3048, 0.45359237, 1 / 120


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def wrap(deg):
    return (deg + 180) % 360 - 180


class Prototype:
    def __init__(self, lat=14.6, lon=87.0, alt=7000, speed=250, heading=90, fuel=3000):
        f = self.f = jsbsim.FGFDMExec(None)
        f.set_debug_level(0)
        f.load_model("f16")
        f.set_dt(DT)
        f["ic/h-sl-ft"] = alt / FT
        f["ic/vt-fps"] = speed / FT
        f["ic/lat-geod-deg"] = lat
        f["ic/long-gc-deg"] = lon
        f["ic/psi-true-deg"] = heading
        f["gear/gear-cmd-norm"] = 0
        f["gear/gear-pos-norm"] = 0
        for i in (0, 1):
            f[f"propulsion/tank[{i}]/contents-lbs"] = fuel / LB / 2
        f.run_ic()
        f["propulsion/set-running"] = -1
        f["simulation/do_simple_trim"] = 0
        self.trim_throttle = f["fcs/throttle-cmd-norm"]
        self.bank_cmd = self.climb_cmd = 0.0
        self.i_roll = self.i_pitch = self.i_speed = 0.0

    def step(self, alt, heading, speed):
        f = self.f
        roll = f["attitude/phi-deg"]

        # Heading error -> bank -> aileron
        want = clamp(3.0 * wrap(heading - f["attitude/psi-deg"]), -60, 60)
        self.bank_cmd += clamp(want - self.bank_cmd, -30 * DT, 30 * DT)
        err = self.bank_cmd - roll
        self.i_roll = clamp(self.i_roll + 0.003 * err * DT, -0.2, 0.2)
        aileron = 0.02 * err + self.i_roll - 0.1 * f["velocities/p-rad_sec"]

        # Altitude error -> climb rate -> elevator (negative = nose up)
        want = clamp(0.15 * (alt - f["position/h-sl-ft"] * FT), -50, 50)
        self.climb_cmd += clamp(want - self.climb_cmd, -8 * DT, 8 * DT)
        err = self.climb_cmd - f["velocities/h-dot-fps"] * FT
        self.i_pitch = clamp(self.i_pitch + 0.02 * err * DT, -0.4, 0.4)
        extra_g = 1 / math.cos(math.radians(min(abs(roll), 70))) - 1
        elevator = -(0.03 * err + self.i_pitch + 0.12 * extra_g)
        elevator += 0.3 * f["velocities/q-rad_sec"]

        # Speed error -> throttle (above 0.5 = afterburner)
        err = speed - f["velocities/vt-fps"] * FT
        throttle = self.trim_throttle + 0.05 * err + self.i_speed
        if 0 < throttle < 1 or throttle * err < 0:
            self.i_speed += 0.01 * err * DT

        f["fcs/aileron-cmd-norm"] = clamp(aileron, -1, 1)
        f["fcs/elevator-cmd-norm"] = clamp(elevator, -1, 0.44)
        f["fcs/rudder-cmd-norm"] = clamp(-0.5 * f["aero/beta-deg"], -1, 1)
        f["fcs/throttle-cmd-norm"] = clamp(throttle, 0, 1)
        return f.run()


if __name__ == "__main__":
    jet = Prototype()
    for _ in range(60 * 120):  # climb 1,000 m and turn right by 90 degrees
        jet.step(alt=8000, heading=180, speed=250)
    f = jet.f
    print(f"height  {f['position/h-sl-ft'] * FT:.0f} m")
    print(f"heading {f['attitude/psi-deg']:.1f} deg")
    print(f"speed   {f['velocities/vt-fps'] * FT:.1f} m/s")
    print(f"fuel    {f['propulsion/total-fuel-lbs'] * LB:.0f} kg")
```

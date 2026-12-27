# Air-Craft

A 3D aircraft simulation platform. JSBSim calculates the flight physics, Python
runs the simulation, and a React page shows it.

The full design is in [PROJECT.md](PROJECT.md). Milestones 0 to 11 are built:
two F-16s race around their waypoints, flown by rules or by a network that learned to fly, and every race can be replayed.

## Install on Windows

You need [Python 3.12](https://www.python.org/downloads/), [Node.js 24 LTS](https://nodejs.org) and Git.
In PowerShell:

```powershell
git clone https://github.com/Tejas-lab-source/air-craft.git
cd air-craft\backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cd ..
npm.cmd ci --prefix frontend
```

If PowerShell refuses to run `Activate.ps1`, allow scripts for this window only
and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

## Install on Linux

```bash
git clone https://github.com/Tejas-lab-source/air-craft.git
cd air-craft/backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cd ..
npm ci --prefix frontend
```

## Run the page

On Windows, from the project folder. It starts the server and the page, and opens the browser:

```
.\start.cmd
```

On Linux, from `backend` with the environment active: `python -m aircraft.cli start`.
See [The web page](docs/frontend.md).

## Run from the command line

Run everything from the `backend` folder with the environment active.

```
python -m aircraft.cli fly --seconds 60
```

Fly to 8,000 m and heading 120:

```
python -m aircraft.cli fly --to-alt-m 8000 --to-heading-deg 120
```

Run the controller's step tests and save a plot of each in `data/step_tests` (about 25 seconds):

```
python -m aircraft.cli step-tests
```

Check a scenario file:

```
python -m aircraft.cli validate ../scenarios/presets/preset_4.json
```

Fly a preset as a race, then replay it as a table and a map:

```
python -m aircraft.cli run preset_4 --a rules --b rules --seed 42
python -m aircraft.cli replay preset_4_rules_rules_42
```

See what each jet detects, and from which source:

```
python -m aircraft.cli sense preset_4
```

Train a network to hold height, heading and speed, and watch it fly. See [Training](docs/training.md):

```
python -m aircraft.cli train start hold-1 --stage 1
python -m aircraft.cli hold model:hold-1
```

Start the API server, then watch a live run from a second terminal. See [API server](docs/api.md):

```
python -m aircraft.cli serve
python -m aircraft.cli live preset_4
```

`python -m aircraft.cli fly --help` lists the other options.

## Test

`pytest` runs everything. `pytest -m "not slow"` leaves out the longest tests.

```
pytest
ruff check .
ruff format --check .
mypy
```

## Documentation

- [JSBSim engine](docs/jsbsim_engine.md)
- [Flight Controller](docs/flight_controller.md)
- [JSON messages](docs/contracts.md)
- [Scenarios](docs/scenarios.md)
- [World and wind](docs/world.md)
- [Radar, god mode and jamming](docs/sensors.md)
- [Pilots](docs/pilots.md)
- [Race loop, events and endings](docs/race.md)
- [Recordings](docs/recording.md)
- [Baseline of the rules pilot](docs/baseline.md)
- [Evaluation and model registry](docs/evaluation.md)
- [Training](docs/training.md) and the [training log](docs/training_log.md)
- [The web page](docs/frontend.md)
- [3D view and replay](docs/view3d.md)
- [Play](docs/play.md)
- [Models and training page](docs/training_page.md)
- [The fuel loophole, and honest fuel](docs/fuel_loophole.md)
- [API server, live runs and processes](docs/api.md)
- [Observation](docs/observation.md)
- [Units](docs/units.md)
- [Geography](docs/geo.md)
- [Measured values compared with PROJECT.md](docs/measurements.md)

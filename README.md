# Air-Craft

A 3D aircraft simulation platform. JSBSim calculates the flight physics, Python
runs the simulation, and a React page (later) shows it.

The full design is in [PROJECT.md](PROJECT.md). Milestones 0 to 4 are built:
JSON scenarios with two F-16s in one world, and radar that decides what each jet knows about the other.

## Install on Windows

You need [Python 3.12](https://www.python.org/downloads/) and Git. In PowerShell:

```powershell
git clone https://github.com/Tejas-lab-source/air-craft.git
cd air-craft\backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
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
```

## Run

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

Check a scenario file, and fly a preset with both jets holding their course:

```
python -m aircraft.cli validate ../scenarios/presets/preset_4.json
python -m aircraft.cli run preset_4
```

See what each jet detects, and from which source:

```
python -m aircraft.cli sense preset_4
```

`python -m aircraft.cli fly --help` lists the other options.

## Test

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
- [Observation](docs/observation.md)
- [Units](docs/units.md)
- [Geography](docs/geo.md)
- [Measured values compared with PROJECT.md](docs/measurements.md)

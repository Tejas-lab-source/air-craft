# Air-Craft

A 3D aircraft simulation platform. JSBSim calculates the flight physics, Python
runs the simulation, and a React page (later) shows it.

The full design is in [PROJECT.md](PROJECT.md). Milestones 0 and 1 are built:
one F-16 can be flown from the command line.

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
- [Units](docs/units.md)
- [Geography](docs/geo.md)
- [Measured values compared with PROJECT.md](docs/measurements.md)

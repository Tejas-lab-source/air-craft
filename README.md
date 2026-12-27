# Air-Craft

Two jets race around their waypoints over the Bay of Bengal. You can watch them, race against them, or teach
a new pilot to fly. It all runs on your own computer.

![The start page](docs/images/home.webp)

- **The flight is real physics.** JSBSim, a well-known flight simulator, calculates it 120 times a second.
- **Three kinds of pilots:** simple rules, a network that learned to fly, or you.
- **Every race is recorded**, so you can watch it again from any side.

It is a learning project with clear limits. **The AI does not beat the rules pilot yet.** Read
[what is realistic and what is not](docs/realism.md).

| Simulate: set up, watch, replay | Play: fly yourself | Train: teach and test |
|---|---|---|
| ![Simulate](docs/images/simulate.webp) | ![Play](docs/images/play.webp) | ![Train](docs/images/train.webp) |

## Install on Windows

You need about 3 GB of free space and these three programs:

1. [Python 3.12](https://www.python.org/downloads/)
2. [Node.js 24 LTS](https://nodejs.org)
3. [Git](https://git-scm.com/downloads)

Open **PowerShell** and run these lines one after another:

```powershell
git clone https://github.com/Tejas-lab-source/air-craft.git
cd air-craft\backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cd ..
npm.cmd ci --prefix frontend
```

## Start

In the `air-craft` folder:

```powershell
.\start.cmd
```

The browser opens by itself. Keep the PowerShell window open: it is the server. Press `Ctrl+C` in it to stop.

## Your first flight in five minutes

1. **Watch a race.** Choose **Simulate**, then press **Start race**. Press **4×** to make it faster. The map shows
   where the jets are; the 3D view follows jet A.
2. **Look around.** Try **Cockpit**, **Side** and **Fly-by** above the 3D view. Press **B** to follow the other jet.
3. **Watch it again.** Press **Stop**, then **Watch the replay**. Drag the timeline to any moment.
4. **Fly yourself.** Choose **Play** and press **Start race**. After the countdown, hold `←` or `→` to turn and
   `↑` or `↓` to climb or descend. `W` is faster and `S` is slower. Follow the arrow at the top to waypoint 1.
5. **Take a break** with `P`.

A new installation has no trained models. The rules pilot always works, and **Train** makes your first model.
Training is long: plan about an hour for each model.

## Common problems

| What you see | What to do |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`, then try again. It counts for this window only |
| `py` is not found, or it finds no Python 3.12 | Install Python 3.12 from python.org and open a new PowerShell window |
| `npm.ps1 cannot be loaded` | Type `npm.cmd` instead of `npm` |
| "Server not connected" at the top right | The PowerShell window with `start.cmd` was closed. Start it again; the page connects by itself |
| A port is already in use (8000 or 5173) | Air-Craft is still running in another window. Close that one first |
| "Another race is still running" | Stop the race on Simulate, or end the one on Play |
| The 3D view or the map stays empty | Use a new version of Chrome, Edge or Firefox and switch on hardware acceleration in its settings |
| The picture is not smooth | On Simulate or Play, open **View settings** and switch off **High quality**. Pause a running training |
| No models in the list | They are not part of the download. Train one, or unpack a zip of models into the `data` folder |

## Install on Linux

```bash
git clone https://github.com/Tejas-lab-source/air-craft.git
cd air-craft/backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --prefix ../frontend
python -m aircraft.cli start
```

## More to read

**Begin here:** [the pages](docs/frontend.md) · [what is realistic](docs/realism.md) ·
[command line and checks](docs/command_line.md) · [the full design](PROJECT.md)

| Topic | Pages |
|---|---|
| Using it | [Start page](docs/home.md), [3D view and replay](docs/view3d.md), [Play](docs/play.md), [Models and training](docs/training_page.md) |
| Flying | [JSBSim engine](docs/jsbsim_engine.md), [Flight Controller](docs/flight_controller.md), [World and wind](docs/world.md), [Units](docs/units.md), [Geography](docs/geo.md) |
| Racing | [Scenarios](docs/scenarios.md), [Radar, ship support and jamming](docs/sensors.md), [Pilots](docs/pilots.md), [Race loop](docs/race.md), [Recordings](docs/recording.md) |
| Learning | [Observation](docs/observation.md), [Training](docs/training.md), [Training log](docs/training_log.md), [Evaluation](docs/evaluation.md), [Fuel loophole](docs/fuel_loophole.md), [Baseline](docs/baseline.md) |
| Building | [API server](docs/api.md), [JSON messages](docs/contracts.md), [Measured values](docs/measurements.md), [PROJECT.md against the code](docs/spec_check.md) |

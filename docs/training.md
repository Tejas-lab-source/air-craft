# Training: reward, environment and PPO

**Folder:** `backend/aircraft/rl/`

**Why:** the rules pilot follows rules that a person wrote. Here a network finds its own way of flying, by trying things
and collecting points.

| File | What it does |
|---|---|
| `observation.py` | What the AI sees: 42 numbers |
| `action.py` | What it controls: 3 numbers for height, turn and speed |
| `reward.py` | The points for every decision, part by part |
| `tasks.py` | Which task a seed becomes in each stage |
| `episode.py` | One scored flight with the normal simulation, for any pilot |
| `env.py` | The same as a Gymnasium environment |
| `train.py` | PPO training with checkpoints, pause, resume and stop |
| `../pilots/model.py`, `network.py` | A trained model as a normal pilot |

**One decision (0.1 s):** the AI gets 42 numbers and answers with 3. They become a target, the Flight Controller flies it
for 12 physics steps, and the reward judges the result. PPO then makes good answers a little more likely.

## Commands

From the `backend` folder:

```
python -m aircraft.cli train start hold-1 --stage 1
python -m aircraft.cli train start waypoint-1 --stage 2 --from hold-1
python -m aircraft.cli train status hold-1
python -m aircraft.cli train pause hold-1
python -m aircraft.cli train resume hold-1
python -m aircraft.cli train stop hold-1
python -m aircraft.cli train curves hold-1
python -m aircraft.cli score model:hold-1 --stage 1
python -m aircraft.cli hold model:hold-1
python -m aircraft.cli run preset_1 --a model:waypoint-1 --b rules --no-afterburner
```

- `pause`, `stop` and `status` are typed in a second terminal. The job reacts after its current update, a few seconds later.
- Ctrl+C is safe too: `resume` continues from the last checkpoint, at most 100,000 decisions back.
- A resumed job goes on learning, but not with exactly the same random numbers as a job that never paused.
- When a job ends, its best checkpoint flies all 100 validation seeds and is saved in `data/models/<job>/`, with a
  `model.json` that tells how it was made. "Best" means the fewest failed flights, then the highest reward.
- `data/` is never committed. Model files can run code when they are loaded, so only open files this project made.

## Good to know

- **Seeds:** training uses 0 to 999,999, and all choices use the validation seeds 1,000,000 to 1,000,099. The final test
  seeds are not used anywhere in this code.
- **Afterburner is off** in training, because the baseline to beat flies without it. Fly a model with the same setting.
- **Failed flight** means a crash, a collision, leaving the map, empty tanks or a simulation error. The gates count all of
  them, which is stricter than only counting crashes.
- **Time limit** ends a flight as "truncated". The AI must not think that its flying caused the end.
- **A new stage copies the part of the network that flies.** The part that predicts future points starts fresh, because
  another task gives other points.
- **Speed action 0 does not hold the speed.** It means "the speed I have now", so when a climb slows the jet, the target
  sinks with it. The AI must ask for speed actively. This was the hardest thing to learn in stage 1.

**Tests:** `test_reward.py` (every part by hand), `test_env.py` (Gymnasium check, endings, gates, action format) and
`test_training.py` (start, pause, resume, stages, and a model in a normal race).

# Evaluation and model registry

**Folder:** `backend/aircraft/evaluation/`

**Why:** a high score is not proof. A model must beat the baseline on the same courses, by more than chance.

| File | What it does |
|---|---|
| `score.py` | Flies scored episodes in several processes, and checks the gates of the stages |
| `compare.py` | Paired differences, the bootstrap interval, all metrics, and the decision of section 16.3 |
| `report.py` | Writes `report.md` with tables, two plots, and `results.json` with every flight |
| `registry.py` | The models, their cards, accept or reject, and the one-time final test |

## Commands

```
python -m aircraft.cli tune-rules 245 250 255 260 265
python -m aircraft.cli models list
python -m aircraft.cli models show stage3-1
python -m aircraft.cli models evaluate stage3-1
python -m aircraft.cli models decide stage3-1
python -m aircraft.cli models compare stage3-1 tuned_rules rules --name my-report
```

- **evaluate** flies the model and the baselines on the 100 validation seeds, writes a report, and puts the result in the
  model's card. It does not change the status.
- **decide** accepts or rejects. A model must beat the tuned rules pilot, and the best accepted model if there is one.
- **evaluate --final-test** uses the final test seeds. It refuses unless the model is accepted, and works only once.

## How the decision works

1. **Same courses.** Both pilots fly the same 100 scenarios. A hard course is hard for both, so only the difference on each
   course counts.
2. **Bootstrap.** 100 courses are only a sample. The computer draws 100 of the differences at random, again and again
   (10,000 times), and looks where 95% of the averages fall. If that range includes 0, the difference may be luck.
3. **Accepted** only if the crash rate is not higher, the completion rate is not lower, and the whole range is above 0.

## Good to know

- **Honest fuel:** JSBSim gives free fuel for pumping the throttle, see [measurements](measurements.md). Reports show the
  reward as it is, and also with the fuel that the thrust really needs. The decision uses the normal reward, as
  PROJECT.md says, so read both.
- **Same reward version** for every pilot in a report. Old versions stay in `config/`.
- **Crash rate** counts crashes and collisions. Leaving the map or running out of fuel lowers the completion rate.
- The validation seeds were also used to choose the best checkpoint, so a model looks slightly better there than it is.
  That is why the final test seeds exist.

**Tests:** `backend/tests/test_registry.py`.

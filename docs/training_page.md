# Models and training page

**Code:** `frontend/src/train/`, `frontend/src/pages/Train.tsx`, `backend/aircraft/api/routes/`
(`training`, `models`, `rewards`, `comparisons`), `backend/aircraft/evaluation/comparison.py`,
`config/training.options.v1.json`

## What it is and why

On `/train` you see every model, compare pilots, start a training and judge the result. The page only
asks. The server starts the work in another process, one at a time, so the page can be closed.

```mermaid
flowchart LR
  F["New training"] --> T["Training process"] --> M["Model: candidate"]
  M --> E["Evaluation: 100 courses against the tuned rules pilot"]
  E -- "all three rules hold" --> A["accepted"]
  E -- "one fails" --> R["rejected"]
  M --> P["Fly it on pages 2 and 3"]
```

**Example.** You choose stage 3, `waypoint-1` and reward version 3, and press Start. The training
learns from random courses. Every 100,000 decisions it flies 20 check courses. At the end the best
checked copy flies all 100 and becomes the model `stage3-v3-1`, a candidate. On its page you press
Evaluate. If its score is clearly above the tuned rules pilot's, you may accept it.

## The rules behind it

- **Training, checking and the final test use different courses.** Training may use 0 to 999,999 only.
  The server refuses others beside the field "Training courses". A comparison has no field for seeds at
  all. The final test counts once, so only the command line can start it, for an accepted model.
- **One reward version judges all models**: version 3 now. It does not matter with which one they were
  trained. An evaluation with an older version does not count any more, and the list says "evaluate
  again".
- **You cannot accept a model by hand.** The button does what the evaluation decided.
- **A reward version never changes.** Changed values get a name and a new number from 101. They are in
  `data/rewards/`, so they are not in Git. The project's own versions are in `config/`.
- **A name cannot be used twice**, so a training can never replace a model.
- **The time left** comes from the measured speed since the last start, with the time of all checks. A
  pause does not count. The last check of the finished pilot comes on top.
- Training, evaluations and comparisons run with a lower priority, so a live flight goes first. It can
  still stutter.
- Closing the server window pauses a training. "Resume" continues from the saved copy.

## What the charts tell

| Chart | Good sign |
|---|---|
| Reward per flight, check flights | Rises, then stays. The learning line is lower, because it also tries things out |
| Failed flights | 0% |
| Throttle flicker | Falls. The rules pilot needs about 0.006 |
| Reward parts | Show where points come from. A sudden gain in one part can be a trick |
| Change per update (PPO) | Usually below 0.03 |

A chart that rises is not proof. Only the evaluation decides.

## Known limits

- Curves are on the computer where the model was trained. Trainings from before this page have no
  throttle flicker and no measured speed.
- Stage 1 always uses the hold reward. Its values cannot be changed here.
- Trainings and models cannot be deleted from the page.

## How it is tested

- `test_server.py`: a real training is started, watched, goes on without a page, is paused, resumed and
  stopped, and its model flies against a rules pilot and a person. A real comparison.
- `test_api.py`: every wrong value names its field, other seeds are refused, reward versions never
  change, time left.
- `train.test.tsx`: defaults, help texts, errors beside their fields, saving a reward version, reasons
  and buttons of a decision, sorting, live charts.

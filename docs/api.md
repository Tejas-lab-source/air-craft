# API server

**Code:** `backend/aircraft/api/`, `simulation/live.py`, `simulation/children.py`, `pilots/human.py`,
`contracts/live.py`, `contracts/api.py`

## What it is and why

The browser cannot run JSBSim. It talks to this server instead: REST for single questions
("start a race"), and a WebSocket for the live stream. The server itself never runs physics, because
one busy calculation would make every browser wait.

```mermaid
flowchart LR
  B["Browser or test client"] <-- "REST, WebSocket" --> S["API server"]
  S <-- pipe --> R["Run process"]
  S -- starts --> T["Training or evaluation process"] --> W["Its workers"]
```

## Start it

```
python -m aircraft.cli serve
python -m aircraft.cli live preset_4
python -m aircraft.cli live preset_4 --play B
```

The second and third command are the test client and need a second terminal. `--play B` flies jet B
in a gentle right turn and prints only what the pilot of B may see.
All addresses, with a form to try them: <http://127.0.0.1:8000/docs>. That page needs internet for
its design files. The addresses are those of PROJECT.md section 18.

## One message on its way

1. The run process works out from the clock how many steps are due, flies them, and sends snapshots
   through a pipe: 30 per second, or 60 when a human flies.
2. A thread in the server reads the pipe at once, so the run never waits for the server.
3. Each connected browser has a **mailbox**. It keeps every event but only the newest snapshot,
   in the order they came.
4. For a player, the **view filter** builds a new message from the player's own jet and contacts.

**Example.** At 0 s of preset 4 the jets are 190 km apart. The spectator gets A and B. The player of
B gets `own` (jet B) and `contacts: []`. There is no trace of A in the text.

## The view filter

It copies fields by name from an allowed list. It never removes fields from the full message. When
somebody adds a field later, it stays hidden until it is written in `view_filter.py`. The opposite
way would leak it until somebody remembers to remove it. Events are filtered too: `too_close` is not
sent to a player, because it would tell about a jet that no radar has found.

The spectator view shows everything. There is no login, so a player who opens the spectator view of
the same run can cheat. That is fine on one computer; it would not be on a network.

## Rules worth knowing

| Situation | What happens |
|---|---|
| Second run, or second training or evaluation | Error 409 with the name of the active one |
| Spectator leaves | The run goes on |
| Player leaves | The run pauses, and goes on when the player is back |
| A human takes part | The race waits for the player, and the speed stays 1 |
| No command for 0.5 s | The wings are levelled and the speed is held |
| Invalid or forbidden command | An error message; the run is not affected |
| Computer too slow | A backlog over 0.25 s is dropped, and `slower_than_real_time` becomes true |
| Run stopped by a command | The recording ends with the reason `stopped` |
| Run process dies | State `failed`; the server stays up |
| A model takes part that never had afterburner | Both jets fly without it, so that the race is fair |

Close codes of the WebSocket: 4404 unknown run or job, 4403 no human flies this jet.

## No process is left behind

- **Normal stop (Ctrl+C):** the server asks the run to stop, so its recording is complete, and asks a
  training to pause, so it can be resumed. After 3 s and 8 s it ends them itself. A training that is
  ended like this goes on from its last checkpoint.
- **Server killed or crashed:** nobody can ask any more. So every child waits for the end of its
  parent in a small thread, then ends its own workers and itself.
- Ctrl+C reaches all processes of a console at the same moment. The children and their workers ignore
  it and wait for the server's request. CI on Windows found that the workers did not do this at first:
  they died, and the training ended as `failed` instead of `paused`.

## Only for this computer

The server listens on `127.0.0.1`. It also refuses requests that carry the address of another
website (`Origin`) or another name (`Host`). CORS alone does not protect WebSockets: without this
check, any web page you visit could stop your run.

## Found while testing: old pictures in the system's buffer

A mailbox that keeps only the newest snapshot is not enough. The operating system stores data for a
slow browser as well. In a first test, a client that read nothing for 12 s then got all 367 old
snapshots: nothing had been dropped, and its picture was many seconds old. Now the server asks for a
small send buffer (16 KB). The same client got 118, then jumped to the present.

## How it is tested

- `tests/test_live.py`: filter, mailbox, real-time pacing with a fake clock, human pilot.
- `tests/test_api.py`: REST addresses, wrong input, other websites.
- `tests/test_server.py` (slow): a real server process. An undetected jet never reaches the player,
  a client that reads nothing does not slow a run at speed 8, a killed run leaves the server up, and
  stopping **or killing** the server leaves no process, also during a training with workers.

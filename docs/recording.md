# Recordings

**Folders:** `backend/aircraft/recording/`, `backend/aircraft/storage/`. Files go to `data/recordings/`, which Git
ignores.

**Why:** a run that is saved can be watched again, compared and checked.

| Line | Contents |
|---|---|
| First | Header: the full scenario, pilots, seed, versions and Git commit |
| Middle | Snapshots (30 a second) and events, in time order |
| Last | Result: winner, times, fuel per leg, contact times and closest distance |

- The file is compressed text, one JSON message per line. A preset race of 16 minutes is about 1.5 MB.
- **The same run gives exactly the same file**, byte for byte, on the same computer and code version. Running it again
  replaces the old file.
- **A cut-off file still opens.** Everything up to the last complete line is kept. While a run is going on, the file on
  disk is about one second behind.
- `+changes` after the Git commit means that files had been edited since that commit.
- An ID may only contain letters, digits, hyphens and underscores, so it can never point to another folder.

**Tests:** `backend/tests/test_recording.py`.

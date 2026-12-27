# Play

**Code:** `frontend/src/play/`, `frontend/src/pages/Play.tsx`, `frontend/src/store/player.ts`,
`backend/aircraft/pilots/human.py`, `scenarios/quick_race.json`, `config/keyboard.v1.json`

## What it is and why

On `/play` a person races a rules pilot or a trained model. It uses the same simulation as every
other run, so the jet obeys the same physics, and the race is recorded and can be replayed on page 2.

## Controls

| Assisted (keyboard) | | Direct (gamepad) | |
|---|---|---|---|
| ← or A, → or D | Bank and turn | Left stick ← → | Roll |
| ↑, ↓ | Climb, descend | Left stick back, forward | Nose up, down |
| W, S | Faster, slower | Right stick ← → | Rudder |
| | | Right, left trigger | More, less power |

Both: **P** pauses, **C** changes the camera.

**Assisted:** a key only says what you want, such as 60° of bank to the right. The Flight Controller
flies it. Released keys ask for level flight, and the jet rolls back at 30° per second. It keeps the
speed you chose. **Direct:** the stick goes to the jet's own fly-by-wire, and nothing levels the
wings. The dead zone ignores a stick that does not rest exactly in the middle.

**Example.** The guide says "44° right, 100 m down". You hold →. The page sends `bank_deg: 60` at
once and then 20 times a second. At about 10° left you release the key. The page sends `bank_deg: 0`,
and the jet levels out near the right heading.

## Two halves that never meet

```mermaid
flowchart LR
  S["Server"] -- "view=player: own jet, own contacts" --> P["Player's store and clock"] --> L["Left: 3D, guide, radar"]
  S -- "view=spectator: everything" --> Q["Spectator's store and clock"] --> R["Right: map"]
```

- The server sends a player only the own jet and the own contacts (`api/view_filter.py`).
- The player's code never imports the spectator's stores. A test follows every import and fails if
  somebody connects them.
- The player's scenario has the other jet, its course and its ship removed.
- The radar and the diamond in the 3D view show **reports**, with their age. They are not the true
  position. An old report fades, because the jet has moved on.

You can still look across at the map, as with a friend's screen. **Hide map** helps, and **Open map
in second window** moves it to another screen.

## The race

1. The run is prepared. With a model this takes some seconds.
2. 3, 2, 1. The server starts the race when the player's connection arrives, so nobody starts early.
3. When the window loses its focus, the page releases every key, tells the jet, and pauses. A browser
   does not say when a key goes up in another window, so otherwise the jet would turn for ever.
   Clicking the second window pauses too.
4. After the result, **Watch the replay** opens the recording on page 2.

Leaving the page ends the race. If the browser is closed during the countdown, a race can stay behind.
The next start on page 3 ends it, and page 2 shows a button for it.

## The quick race

59 km for each jet, equal to within 2 m, in two lanes about 9 km apart. The rules pilot needs about
4:25. Both jets have a support ship, because side by side the own radar looks past the other jet.

## How long a key takes

Turn on **View settings → Key delay** and press ← and → a few times.

- **Key to picture:** until the first picture that has your key in it. The target is under 100 ms.
- **Key to 1° of bank:** until the jet has really moved. It is longer, because a jet has weight. It
  depends on what the jet was doing, so compare only similar moments.

The screen itself adds some milliseconds that a page cannot measure.

| Measured on the build machine, without a graphics card | Pictures per second | Key to picture |
|---|---|---|
| Normal window with the map | 25 | 146 ms, **over the target** |
| Small window without the map | 60 | 62 ms |

Of this, the server's answer takes about 11 ms, and 33 ms are the smoothing of section 19.1. The rest
is drawing. So the target needs about 60 pictures per second. **It is not measured on the owner's
laptop yet.** If it is too slow there: turn off high quality, hide the map, or close other programs.

While measuring, one real delay was found and fixed: some answers waited 40 ms, because the server's
socket held small messages back.

## Known limits

- A real gamepad was not tested, only a simulated one. The layout is the browsers' "standard" one.
- The race ends when both jets have finished. **End race** ends it earlier.

## How it is tested

- `play.test.tsx`: key and stick signs, dead zone, guide across north, radar directions, no shared
  store, the own part of the scenario, focus loss, unplugged gamepad, countdown, leaving the page.
- `test_quick_race.py`: equal courses; a player that can only hold and release the keys finishes from
  both sides. It reads the same `config/keyboard.v1.json` as the page.
- `test_server.py`: a real player connection never contains the undetected jet.
- By hand in a real browser: the whole quick race with real key events, 4:06.3 against 4:17.2.

# Start page

**Code:** `frontend/src/pages/Home.tsx`, `frontend/src/home/`

## What it is and why

The first page says in two sentences what Air-Craft is and leads to the three others. Below are the five latest
recordings and the accepted models. A click on a recording opens its replay.

## How it works

1. The text, the buttons and a still picture of the scene come first. Here, the first words appeared after about
   0.05 seconds.
2. Then the browser loads the 3D scene, which covers the still picture. It uses the jet, sea and sky of the
   [3D view](view3d.md).
3. The other pages load when they are opened. Before, every visit loaded the map and the 3D view first.

| Situation | What happens |
|---|---|
| The computer asks for less motion | One 3D picture that stands still |
| The browser has no 3D | The still picture stays, and everything else works |
| The server is away | A message. The lists fill by themselves when it is back |

The jet here is only decoration. It shows no race, and no physics is calculated in the browser.

`hero.webp` is a picture of our own scene. After a change of the scene, take it again with reduced motion.

## How it is tested

`src/pages/home.test.tsx` runs without 3D: the three buttons, empty lists, five of seven recordings, a recording
that does not open, accepted models only, server away, unknown address. The 3D scene, less motion and missing 3D
were checked in a real browser.

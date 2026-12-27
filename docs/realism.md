# What is realistic, and what is not

Air-Craft is a learning project. Use it to learn about flight control, simulation and AI. Do not use it to
judge a real aircraft, a real radar or a real pilot.

## In short

- **The flight is calculated, not animated.** Every movement comes from a known physics program.
- **The radar is our own simple model.** Its numbers are sensible guesses, not measured ones.
- **The AI does not beat the rules pilot yet.** It learned to fly the courses, but the simple rules are still better.

## Realistic

| Part | Why |
|---|---|
| Forces, mass, fuel and wind | JSBSim calculates them 120 times a second from air data of a public F-16 model |
| The jet's own flight computer | It is part of that model. Our autopilot only moves stick, rudder and throttle |
| Fuel and weight | The jet gets lighter as it burns fuel |
| Nobody cheats | Every pilot gets only its own flight data and what its sensors report. No pilot sees the true position of the other jet |
| Races repeat exactly | The same scenario, pilots, seed and code give the same race on the same computer |

## Simplified

| Part | What we do | In reality |
|---|---|---|
| The aircraft | A model made from public reports. We have **not** compared its climb, turns or fuel use with published data | Every aircraft differs, and much is not public |
| Fuel while the throttle moves | JSBSim lets a pumped throttle burn up to 41% less. We leave it and score "honest fuel" instead ([more](fuel_loophole.md)) | A real engine has no such gift |
| Radar | A cone with a fixed range. Inside it, the other jet is always seen | It depends on size, angle, height, weather and chance |
| Sensor errors, delays, jamming | Chosen numbers: for example 100 m of error, and half the range when jammed | Not known to us |
| Support ship | Stands still, cannot fail, and has two circles for its limits | Ships move, and the curved Earth hides low aircraft |
| Weather | The same wind everywhere. No turbulence, clouds or rain | Changes with height and place |
| Sea and land | A flat sea at height 0. Land is only drawn, so there is nothing to hit but the sea | Terrain and waves |
| Take-off and landing | None. A race begins in the air | |
| The 3D jet | Our own simple shape. It is not a real aircraft | |
| The names of the two sides | Only labels. They change nothing | |

There are no weapons, no targeting and no combat, on purpose.

## The AI, honestly

All pilots flew the same courses, which no model trained on. The score counts progress, time and honest fuel.

| Pilot | Courses | Score | Against the tuned rules pilot (95% interval) |
|---|---|---|---|
| Tuned rules pilot | 100 | **114.1** | |
| `waypoint-1`, the best model so far | 100 | 110.9 | -3.15 (-3.35 to -2.95) |
| `stage3-1` | 50 | 111.0 | -3.30 (-3.66 to -2.95) |

- The models finish every course and do not crash. They only need more fuel, and their throttle flickers.
- The interval is far below zero, so this is not bad luck. The models are really worse.
- `stage3-1` once looked almost as good. That was the trick with the pumped throttle.
- No model has been trained with honest fuel yet, so nobody knows whether one will win.
- The rules pilot does not learn. It flies towards the next waypoint. That is hard to beat, because the courses are simple.
- The models learned alone. Racing against a second jet has not been trained yet.

A model counts as better only when it passes the [evaluation](evaluation.md). A high reward in training is not proof.

## Not measured

- The speed of the pages on the owner's laptop.
- Direct flying with a real gamepad.

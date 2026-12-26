# Geography

**File:** `backend/aircraft/simulation/geo.py`

**Why:** positions are latitude and longitude, but waypoints, radar and the 3D view need metres.
The Earth is slightly flattened (the WGS84 shape). Treating it as a ball would be wrong by up to
about 0.5%, so we use Vincenty's formulas, which are accurate to under a millimetre.

| Function | In | Out |
|---|---|---|
| `distance_m` | Two positions | Metres along the surface |
| `bearing_deg` | Two positions | Direction to leave in: 0 = north, 90 = east |
| `destination` | Position, bearing, distance | The position you arrive at |
| `to_local`, `from_local` | Map origin and a position | Metres east and north, and back |
| `wrap_360` | Any angle | The same angle from 0 up to, not including, 360 |

**Example:** from (14.6, 87.2) to (14.6, 87.6) is 43,099 m on a bearing of 89.95 degrees.

**Good to know**

- Height is not included. Combine it with the surface distance when 3D distance is needed.
- In local metres, distance and direction from the origin are exact. Between two points that are
  both far from the origin, use `distance_m`.
- Points on almost exactly opposite sides of the Earth raise an error.

**Tests:** `backend/tests/test_geo.py`, against GeographicLib and a published survey line. An engine
test also checks that JSBSim's own position moves as far as speed and time say it should.

// From latitude, longitude and height to metres in the 3D world: x east, y up, z south, measured
// from the centre of the battle area.
import { MathUtils, Quaternion, Vector3 } from "three";
import { toLocal, type Point } from "../map2d/geo";
import { toQuaternion, type Angles } from "../store/orientation";

export function place(center: Point, at: Point, alt_m: number, target = new Vector3()): Vector3 {
  const { east, north } = toLocal(center, at);
  return target.set(east, alt_m, -north);
}

/** Where true north is at a point, as a heading in the flat 3D world. It is 0 at the centre, and up
 * to half a degree at the edge, because lines to the north pole come closer together. */
export function northHeading(center: Point, at: Point): number {
  const here = toLocal(center, at);
  const there = toLocal(center, { lat: at.lat + 0.01, lon: at.lon });
  return Math.atan2(there.east - here.east, there.north - here.north) * MathUtils.RAD2DEG;
}

/** The attitude in the 3D world, so that the nose points where the jet flies. */
export function attitude(center: Point, jet: Point & Angles, target = new Quaternion()): Quaternion {
  const heading_deg = jet.heading_deg + northHeading(center, jet);
  return toQuaternion({ heading_deg, pitch_deg: jet.pitch_deg, roll_deg: jet.roll_deg }, target);
}

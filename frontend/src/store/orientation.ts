// How a jet stands in space. Three.js has x to the east, y up and z to the south, and our jet model
// looks along -z with its right wing along +x.
import { Euler, MathUtils, Quaternion } from "three";

export interface Angles {
  heading_deg: number;
  pitch_deg: number;
  roll_deg: number;
}

const euler = new Euler();
const from = new Quaternion();
const to = new Quaternion();

/** Heading turns clockwise, so it is negative around the upward axis. So is a roll to the right. */
export function toQuaternion(angles: Angles, target = new Quaternion()): Quaternion {
  const { heading_deg, pitch_deg, roll_deg } = angles;
  euler.set(
    pitch_deg * MathUtils.DEG2RAD,
    -heading_deg * MathUtils.DEG2RAD,
    -roll_deg * MathUtils.DEG2RAD,
    "YXZ",
  );
  return target.setFromEuler(euler);
}

export function toAngles(quaternion: Quaternion): Angles {
  euler.setFromQuaternion(quaternion, "YXZ");
  return {
    heading_deg: (-euler.y * MathUtils.RAD2DEG + 360) % 360,
    pitch_deg: euler.x * MathUtils.RAD2DEG,
    roll_deg: -euler.z * MathUtils.RAD2DEG,
  };
}

/** The shortest turn between two attitudes. Blending the three angles one by one would spin the jet
 * the long way at north, and tumble it when it is upside down. */
export function blendAngles(a: Angles, b: Angles, part: number): Angles {
  return toAngles(toQuaternion(a, from).slerp(toQuaternion(b, to), part));
}

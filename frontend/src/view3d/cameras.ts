// Where each camera stands. All positions are in metres from the followed jet, which is at 0, 0, 0.
import { MathUtils, Matrix4, Quaternion, Vector3 } from "three";
import type { CameraKind } from "../store/view";

export const CAMERA_NAMES: Record<CameraKind, string> = {
  cockpit: "Cockpit",
  chase: "Chase",
  side: "Side",
  tower: "Tower",
  flyby: "Fly-by",
  free: "Free",
};

export interface Pose {
  position: Vector3;
  rotation: Quaternion;
  fov_deg: number;
}

export interface CameraInput {
  /** Attitude of the followed jet. */
  jet: Quaternion;
  /** Position of the followed jet, in metres from the centre of the battle area. */
  at: Vector3;
  speed_mps: number;
  /** The waypoint that the jet flies to, in the same metres. */
  waypoint: Vector3;
  /** How many recorded seconds pass in one second. */
  playSpeed: number;
}

const UP = new Vector3(0, 1, 0);
const JET = new Vector3();
const EYE = new Vector3(0, 1.02, -3.1); // the pilot's head

/** The nose direction without its roll, so that a camera shows the bank instead of following it. */
function forwardOf(jet: Quaternion): Vector3 {
  return new Vector3(0, 0, -1).applyQuaternion(jet);
}

function lookAt(position: Vector3, target: Vector3, fov_deg: number): Pose {
  const rotation = new Quaternion().setFromRotationMatrix(
    new Matrix4().lookAt(position, target, UP),
  );
  return { position, rotation, fov_deg };
}

function cockpit({ jet }: CameraInput): Pose {
  return { position: EYE.clone().applyQuaternion(jet), rotation: jet.clone(), fov_deg: 70 };
}

function chase({ jet }: CameraInput): Pose {
  const forward = forwardOf(jet);
  const position = forward.clone().multiplyScalar(-27).addScaledVector(UP, 7);
  return lookAt(position, forward.multiplyScalar(18), 55);
}

/** From the right, level with the jet. */
function side({ jet }: CameraInput): Pose {
  const right = forwardOf(jet).cross(UP).normalize();
  return lookAt(right.multiplyScalar(28).addScaledVector(UP, 2), JET, 45);
}

/** From a mast in the sea near the next waypoint, through a telescope that follows the jet. */
function tower({ at, waypoint }: CameraInput): Pose {
  const mast = new Vector3(waypoint.x + 2500, 60, waypoint.z + 2500);
  const position = mast.sub(at);
  const fov = 2 * Math.atan(16 / position.length()) * MathUtils.RAD2DEG;
  return lookAt(position, JET, MathUtils.clamp(fov, 0.02, 50));
}

/** Stands still beside the way ahead, lets the jet pass, and then moves to the next place. */
export class FlyBy {
  private stand: Vector3 | null = null;

  pose({ jet, at, speed_mps, playSpeed }: CameraInput): Pose {
    const reach = Math.max(120, 2.2 * speed_mps * playSpeed);
    const isFar = this.stand !== null && this.stand.distanceTo(at) > reach * 1.05;
    if (this.stand === null || isFar) {
      const forward = forwardOf(jet);
      const right = forward.clone().cross(UP).normalize();
      this.stand = at
        .clone()
        .addScaledVector(forward, reach * 0.9)
        .addScaledVector(right, 32)
        .addScaledVector(UP, 8);
      this.stand.y = Math.max(this.stand.y, 5); // never under the sea
    }
    return lookAt(this.stand.clone().sub(at), JET, 50);
  }
}

/** Every camera except fly-by, which remembers its place, and free, which the mouse moves. */
export const FIXED_CAMERAS = { cockpit, chase, side, tower };

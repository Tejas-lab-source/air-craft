// The way to the next waypoint, from the player's own position and own course.
import { toLocal, type Point } from "../map2d/geo";

export interface Guide {
  /** Degrees to turn: positive is to the right. */
  turn_deg: number;
  distance_m: number;
  /** How much higher the waypoint is. Negative is lower. */
  up_m: number;
}

const DEG = 180 / Math.PI;

export function turnTo(from: Point & { heading_deg: number }, to: Point): number {
  const { east, north } = toLocal(from, to);
  const bearing = Math.atan2(east, north) * DEG;
  return ((((bearing - from.heading_deg + 180) % 360) + 360) % 360) - 180;
}

export function guideTo(
  jet: Point & { heading_deg: number; alt_m: number },
  waypoint: Point & { alt_m: number },
): Guide {
  const { east, north } = toLocal(jet, waypoint);
  return {
    turn_deg: turnTo(jet, waypoint),
    distance_m: Math.hypot(east, north),
    up_m: waypoint.alt_m - jet.alt_m,
  };
}

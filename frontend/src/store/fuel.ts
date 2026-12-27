// Fuel per waypoint leg. The server adds it up at every physics step and sends the finished legs.
// For the leg that is being flown, what is missing in the tanks since then is the answer.
import type { AircraftId, AircraftSnapshot } from "../types";

/** Used fuel of the finished legs, in kg. */
export type Legs = Record<AircraftId, readonly number[]>;

export const NO_LEGS: Legs = { A: [], B: [] };

/** Used fuel of one leg, or null when it has not begun. */
export function legFuel(
  finished: readonly number[],
  index: number,
  jet: Pick<AircraftSnapshot, "waypoint" | "fuel_kg">,
  startFuel_kg: number,
): number | null {
  if (index < jet.waypoint) return finished[index] ?? null;
  // Around a waypoint, the totals may arrive a moment later than the snapshot.
  if (index > jet.waypoint || finished.length < index) return null;
  const before = finished.slice(0, index).reduce((sum, leg) => sum + leg, 0);
  return Math.max(0, startFuel_kg - before - jet.fuel_kg);
}

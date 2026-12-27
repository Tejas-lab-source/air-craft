// Fuel per waypoint leg while the run is going on. It only subtracts tank readings of the server.
// When the run has ended, the server's own result replaces these numbers.
import type { AircraftId, AircraftResult, Scenario, Snapshot } from "../types";

export interface LegFuel {
  /** Tank reading at the start of the leg. Null when we were not connected at that moment. */
  from_kg: number | null;
  /** Tank reading at the waypoint. Null while the leg goes on, or when we missed it. */
  to_kg: number | null;
}

export type Legs = Record<AircraftId, LegFuel[]>;

export function newLegs(scenario: Scenario): Legs {
  const legs: Legs = { A: [], B: [] };
  for (const jet of scenario.aircraft) {
    legs[jet.id] = (scenario.task.courses[jet.id] ?? []).map((_, i) => ({
      from_kg: i === 0 ? jet.fuel_kg : null, // every run starts with these tanks
      to_kg: null,
    }));
  }
  return legs;
}

/** Look at one step from the last snapshot to the next. Without a last one, nothing is known. */
export function updateLegs(legs: Legs, last: Snapshot | null, next: Snapshot): Legs {
  let result = legs;
  for (const jet of next.aircraft) {
    const before = last?.aircraft.find((other) => other.id === jet.id);
    if (!before || jet.waypoint !== before.waypoint + 1) continue;
    const changed = [...result[jet.id]];
    const [ended, begun] = [changed[before.waypoint], changed[jet.waypoint]];
    if (ended) changed[before.waypoint] = { ...ended, to_kg: jet.fuel_kg };
    if (begun) changed[jet.waypoint] = { ...begun, from_kg: jet.fuel_kg };
    result = { ...result, [jet.id]: changed };
  }
  return result;
}

/** Used fuel of one leg in kg, or null when it is not known or not flown yet. */
export function legFuel(
  legs: LegFuel[],
  index: number,
  now: { waypoint: number; fuel_kg: number } | undefined,
  result: AircraftResult | undefined,
): number | null {
  if (result) return result.legs.find((leg) => leg.waypoint === index)?.fuel_kg ?? null;
  const leg = legs[index];
  if (!leg || leg.from_kg === null) return null;
  if (leg.to_kg !== null) return leg.from_kg - leg.to_kg;
  return now?.waypoint === index ? leg.from_kg - now.fuel_kg : null;
}

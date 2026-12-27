import type { AircraftId, EndReason, RunEvent, RunState } from "../types";

/** 754.5 becomes "12:34.5". */
export function clock(seconds: number): string {
  const tenths = Math.floor(seconds * 10 + 1e-6);
  const minutes = Math.floor(tenths / 600);
  return `${minutes}:${((tenths % 600) / 10).toFixed(1).padStart(4, "0")}`;
}

/** Always three digits, and north is 000, never 360. */
export function heading(degrees: number): string {
  return String(((Math.round(degrees) % 360) + 360) % 360).padStart(3, "0");
}

export function bank(degrees: number): string {
  const rounded = Math.round(Math.abs(degrees));
  if (rounded === 0) return "level";
  return `${rounded}° ${degrees > 0 ? "right" : "left"}`;
}

export const STATE_TEXT: Record<RunState, string> = {
  starting: "Starting",
  waiting_for_player: "Waiting for the player",
  running: "Running",
  paused: "Paused",
  finished: "Finished",
  stopped: "Stopped",
  failed: "Failed",
};

const REASON_TEXT: Record<EndReason, string> = {
  all_finished: "Both jets finished their courses",
  crashed: "A jet crashed into the sea",
  collision: "The jets collided",
  left_map: "A jet left the battle area",
  fuel_empty: "A jet ran out of fuel",
  time_limit: "The time limit was reached",
  stopped: "The race was stopped",
  simulation_error: "The simulation reported an error",
};

export function resultText(reason: EndReason, winner: AircraftId | null): string {
  return winner === null ? REASON_TEXT[reason] : `Jet ${winner} wins. ${REASON_TEXT[reason]}`;
}

// A Record, so that TypeScript complains when the server gets a new event.
const EVENT_TEXT: Record<RunEvent["name"], string> = {
  waypoint_reached: "reached waypoint",
  course_finished: "finished its course",
  contact_found: "found the other jet",
  contact_lost: "lost the other jet",
  carrier_link_lost: "lost the link to its ship",
  carrier_link_restored: "has its ship link again",
  too_close: "Jets are too close to each other",
  fuel_low: "is low on fuel",
  fuel_empty: "has no fuel left",
  limit_exceeded: "exceeded a flight limit",
  left_map: "left the battle area",
  crashed: "crashed",
  run_ended: "Race ended",
};

const WARNINGS: readonly RunEvent["name"][] = [
  "too_close",
  "fuel_low",
  "fuel_empty",
  "limit_exceeded",
  "left_map",
  "crashed",
];

export function describeEvent(event: RunEvent): { text: string; isWarning: boolean } {
  const number = event.waypoint === null ? "" : ` ${event.waypoint + 1}`;
  return { text: EVENT_TEXT[event.name] + number, isWarning: WARNINGS.includes(event.name) };
}

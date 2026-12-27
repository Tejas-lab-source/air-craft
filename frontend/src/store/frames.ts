// Smooth movement. The newest snapshots of a live run are kept here, outside React. We draw the
// moment 67 ms ago by blending between two known states, and never guess the future.
import type { LngLat } from "../map2d/geo";
import type { AircraftId, AircraftSnapshot, Snapshot } from "../types";
import { blendAngles } from "./orientation";

export const DELAY_MS = 67; // PROJECT.md section 19.1
export const PLAYER_DELAY_MS = 33;
const KEEP = 12;
const TRAIL_STEP_S = 1;
const TRAIL_POINTS = 4000;

export type Trails = Record<AircraftId, LngLat[][]>;

const mix = (from: number, to: number, part: number) => from + (to - from) * part;

function blendJet(a: AircraftSnapshot, b: AircraftSnapshot, part: number): AircraftSnapshot {
  return {
    ...a, // what cannot be blended, such as contacts, stays as it was until it really changes
    ...blendAngles(a, b, part),
    lat: mix(a.lat, b.lat, part),
    lon: mix(a.lon, b.lon, part),
    alt_m: mix(a.alt_m, b.alt_m, part),
    surfaces:
      a.surfaces && b.surfaces
        ? {
            aileron_deg: mix(a.surfaces.aileron_deg, b.surfaces.aileron_deg, part),
            elevator_deg: mix(a.surfaces.elevator_deg, b.surfaces.elevator_deg, part),
            rudder_deg: mix(a.surfaces.rudder_deg, b.surfaces.rudder_deg, part),
          }
        : a.surfaces,
  };
}

/** A state between two snapshots. Part 0 is the first one and part 1 the second. */
export function blendSnapshots(a: Snapshot, b: Snapshot, part: number): Snapshot {
  if (part <= 0) return a;
  if (part >= 1) return b;
  return {
    ...a,
    sim_time_s: mix(a.sim_time_s, b.sim_time_s, part),
    aircraft: a.aircraft.map((jet) => {
      const next = b.aircraft.find((other) => other.id === jet.id);
      return next ? blendJet(jet, next, part) : jet;
    }),
  };
}

export class Frames {
  readonly trails: Trails = { A: [], B: [] };
  private frames: { at: number; snapshot: Snapshot }[] = [];
  private trailTime = -Infinity;
  private startsNewLine = true;
  private readonly delay_ms: number;

  constructor(delay_ms = DELAY_MS) {
    this.delay_ms = delay_ms;
  }

  add(snapshot: Snapshot, now: number): void {
    this.frames.push({ at: now, snapshot });
    if (this.frames.length > KEEP) this.frames.shift();
    if (snapshot.sim_time_s < this.trailTime + TRAIL_STEP_S) return;
    this.trailTime = snapshot.sim_time_s;
    for (const jet of snapshot.aircraft) {
      const lines = this.trails[jet.id];
      if (this.startsNewLine) lines.push([]);
      const line = lines.at(-1)!;
      line.push([jet.lon, jet.lat]);
      if (line.length > TRAIL_POINTS) line.shift();
    }
    this.startsNewLine = false;
  }

  /** After a lost connection we do not know the way between, so the trail gets a gap. */
  breakTrail(): void {
    this.frames = [];
    this.startsNewLine = true;
  }

  /** The state to draw now, or null when nothing has arrived. */
  sample(now: number): Snapshot | null {
    const time = now - this.delay_ms;
    const after = this.frames.findIndex((frame) => frame.at > time);
    if (after === -1) return this.frames.at(-1)?.snapshot ?? null;
    const next = this.frames[after]!;
    const last = this.frames[after - 1];
    if (!last) return next.snapshot;
    return blendSnapshots(last.snapshot, next.snapshot, (time - last.at) / (next.at - last.at));
  }
}

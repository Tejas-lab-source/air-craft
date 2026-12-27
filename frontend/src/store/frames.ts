// Smooth movement. The newest snapshots are kept here, outside React, and the map draws the moment
// 67 ms ago by blending between two known states. It never guesses the future.
import type { LngLat } from "../map2d/geo";
import type { AircraftId, AircraftSnapshot, Snapshot } from "../types";

export const DELAY_MS = 67; // PROJECT.md section 19.1
const KEEP = 12;
const TRAIL_STEP_S = 1;
const TRAIL_POINTS = 4000;

/** The way from one angle to another the short way round: from 359 to 1 it passes 0, not 180. */
export function blendAngle(from: number, to: number, part: number): number {
  const turn = ((((to - from + 180) % 360) + 360) % 360) - 180;
  return (((from + turn * part) % 360) + 360) % 360;
}

const blend = (from: number, to: number, part: number) => from + (to - from) * part;

function blendJet(a: AircraftSnapshot, b: AircraftSnapshot, part: number): AircraftSnapshot {
  return {
    ...b,
    lat: blend(a.lat, b.lat, part),
    lon: blend(a.lon, b.lon, part),
    alt_m: blend(a.alt_m, b.alt_m, part),
    heading_deg: blendAngle(a.heading_deg, b.heading_deg, part),
    pitch_deg: blend(a.pitch_deg, b.pitch_deg, part),
    roll_deg: blendAngle(a.roll_deg, b.roll_deg, part),
  };
}

export class Frames {
  readonly trails: Record<AircraftId, LngLat[][]> = { A: [], B: [] };
  private frames: { at: number; snapshot: Snapshot }[] = [];
  private trailTime = -Infinity;
  private startsNewLine = true;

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
  sample(now: number): AircraftSnapshot[] | null {
    const time = now - DELAY_MS;
    const after = this.frames.findIndex((frame) => frame.at > time);
    if (after === -1) return this.frames.at(-1)?.snapshot.aircraft ?? null;
    const next = this.frames[after]!;
    const last = this.frames[after - 1];
    if (!last) return next.snapshot.aircraft;
    const part = (time - last.at) / (next.at - last.at);
    return next.snapshot.aircraft.map((jet) => {
      const before = last.snapshot.aircraft.find((other) => other.id === jet.id);
      return before ? blendJet(before, jet, part) : jet;
    });
  }
}

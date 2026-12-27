// A recording that is shown again. All of it is in memory, so jumping to any moment is instant.
import { create } from "zustand";
import { api, messageOf } from "../services/api";
import type { LngLat } from "../map2d/geo";
import type {
  AircraftId,
  RecordingHeader,
  RecordingInfo,
  RecordingLine,
  RunEvent,
  RunResult,
  Snapshot,
} from "../types";
import { blendSnapshots, type Trails } from "./frames";
import type { Legs } from "./fuel";

export interface Recording {
  header: RecordingHeader;
  snapshots: Snapshot[];
  events: RunEvent[];
  /** Null when the recording was cut off. */
  result: RunResult | null;
  legs: Legs;
  /** One point per second for each jet. */
  tracks: Record<AircraftId, { times: number[]; points: LngLat[] }>;
  end_s: number;
}

export function parseRecording(text: string): Recording {
  const lines = text
    .split("\n")
    .filter((line) => line !== "")
    .map((line) => JSON.parse(line) as RecordingLine);
  const header = lines[0];
  const snapshots = lines.filter((line): line is Snapshot => line.type === "state");
  if (header?.type !== "header" || snapshots.length === 0) {
    throw new Error("This recording is empty or damaged");
  }
  const result = lines.find((line): line is RunResult => line.type === "result") ?? null;
  return {
    header,
    snapshots,
    events: lines.filter((line): line is RunEvent => line.type === "event"),
    result,
    legs: legsOf(header, snapshots, result),
    tracks: tracksOf(snapshots),
    end_s: snapshots.at(-1)!.sim_time_s,
  };
}

/** From the result, which is exact. A cut-off recording has none, but its snapshots tell it too. */
function legsOf(header: RecordingHeader, snapshots: Snapshot[], result: RunResult | null): Legs {
  const legs: Record<AircraftId, number[]> = { A: [], B: [] };
  if (result !== null) {
    for (const jet of result.aircraft) {
      legs[jet.id] = jet.legs.filter((leg) => leg.reached).map((leg) => leg.fuel_kg);
    }
    return legs;
  }
  for (const { id, fuel_kg } of header.scenario.aircraft) {
    let from = fuel_kg;
    for (const snapshot of snapshots) {
      const jet = snapshot.aircraft.find((entry) => entry.id === id);
      if (jet && jet.waypoint > legs[id].length) {
        legs[id].push(from - jet.fuel_kg);
        from = jet.fuel_kg;
      }
    }
  }
  return legs;
}

function tracksOf(snapshots: Snapshot[]): Recording["tracks"] {
  const tracks: Recording["tracks"] = { A: { times: [], points: [] }, B: { times: [], points: [] } };
  let next = 0;
  for (const { sim_time_s, aircraft } of snapshots) {
    if (sim_time_s < next) continue;
    next = sim_time_s + 1;
    for (const jet of aircraft) {
      tracks[jet.id].times.push(sim_time_s);
      tracks[jet.id].points.push([jet.lon, jet.lat]);
    }
  }
  return tracks;
}

/** How many entries of a sorted list are at or before a time. Halving is fast at any length. */
function countUntil(length: number, timeOf: (index: number) => number, time: number): number {
  let [low, high] = [0, length];
  while (low < high) {
    const middle = (low + high) >> 1;
    if (timeOf(middle) <= time) low = middle + 1;
    else high = middle;
  }
  return low;
}

/** The recorded state at any time, blended between two snapshots. */
export function stateAt({ snapshots }: Pick<Recording, "snapshots">, time: number): Snapshot {
  const after = countUntil(snapshots.length, (i) => snapshots[i]!.sim_time_s, time);
  const last = snapshots[Math.max(0, after - 1)]!;
  const next = snapshots[after];
  if (after === 0 || !next) return last;
  return blendSnapshots(last, next, (time - last.sim_time_s) / (next.sim_time_s - last.sim_time_s));
}

/** The way flown until this state. */
export function trailsAt({ tracks }: Pick<Recording, "tracks">, state: Snapshot): Trails {
  const trails: Trails = { A: [], B: [] };
  for (const jet of state.aircraft) {
    const { times, points } = tracks[jet.id];
    const count = countUntil(times.length, (i) => times[i]!, state.sim_time_s);
    trails[jet.id] = [[...points.slice(0, count), [jet.lon, jet.lat]]];
  }
  return trails;
}

export interface ReplayState {
  list: RecordingInfo[] | null;
  /** The ID that is being loaded. */
  loading: string | null;
  error: string | null;
  recording: Recording | null;
  isPlaying: boolean;
  speed: number;
  /** The recorded time that was shown at the moment `since`, on the browser's clock. */
  time_s: number;
  since: number;

  loadList(): Promise<void>;
  open(id: string): Promise<void>;
  close(): void;
  play(): void;
  pause(): void;
  jump(time_s: number): void;
  setSpeed(speed: number): void;
}

/** The recorded time to show at `now`. */
export function replayTime(state: ReplayState, now = performance.now()): number {
  const passed = state.isPlaying ? (Math.max(0, now - state.since) / 1000) * state.speed : 0;
  return Math.min(state.time_s + passed, state.recording?.end_s ?? 0);
}

const CLOSED = { recording: null, loading: null, isPlaying: false, time_s: 0 };

export const useReplay = create<ReplayState>()((set, get) => {
  /** Change something without moving the time that is shown now. */
  const keepTime = (change: Partial<ReplayState>) => {
    const now = performance.now();
    set({ time_s: replayTime(get(), now), since: now, ...change });
  };
  return {
    ...CLOSED,
    list: null,
    error: null,
    speed: 1,
    since: 0,

    async loadList() {
      try {
        set({ list: await api.recordings(), error: null });
      } catch (error) {
        set({ error: messageOf(error) });
      }
    },

    async open(id) {
      set({ loading: id, error: null });
      try {
        const recording = parseRecording(await api.recording(id));
        if (get().loading !== id) return; // another one was chosen meanwhile
        set({ ...CLOSED, recording, isPlaying: true, since: performance.now() });
      } catch (error) {
        if (get().loading === id) set({ loading: null, error: messageOf(error) });
      }
    },

    close: () => set(CLOSED),

    play() {
      const { recording } = get();
      if (recording === null) return;
      const isAtEnd = replayTime(get()) >= recording.end_s;
      keepTime({ isPlaying: true, ...(isAtEnd ? { time_s: 0 } : {}) });
    },

    pause: () => keepTime({ isPlaying: false }),

    jump(time_s) {
      const end = get().recording?.end_s ?? 0;
      keepTime({ time_s: Math.min(Math.max(0, time_s), end) });
    },

    setSpeed: (speed) => keepTime({ speed }),
  };
});

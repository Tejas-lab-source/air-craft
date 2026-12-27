// One loop for everything that moves. In every frame it works out one moment, and the map, the 3D
// view and the panels all draw this same moment. So they can never disagree.
import { useEffect, useState } from "react";
import type { Scenario, Snapshot } from "../types";
import type { Trails } from "./frames";
import { useLive } from "./live";
import { replayTime, stateAt, trailsAt, useReplay } from "./replay";
import { useSetup } from "./setup";

export type Mode = "setup" | "live" | "replay";

export interface Moment {
  mode: Mode;
  scenario: Scenario;
  state: Snapshot;
  trails(): Trails;
}

const NO_TRAILS: Trails = { A: [], B: [] };
const PANELS_EVERY_MS = 100; // numbers that change faster cannot be read

let atStart: Moment | null = null;

/** Before a run, the jets stand at their start positions. */
export function startMoment(scenario: Scenario, mode: Mode = "setup"): Moment {
  if (atStart?.scenario === scenario && atStart.mode === mode) return atStart;
  const state: Snapshot = {
    type: "state",
    version: 1,
    seq: 0,
    sim_time_s: 0,
    aircraft: scenario.aircraft.map((jet) => ({
      id: jet.id,
      lat: jet.start.lat,
      lon: jet.start.lon,
      alt_m: jet.start.alt_m,
      heading_deg: jet.start.heading_deg,
      pitch_deg: 0,
      roll_deg: 0,
      speed_mps: jet.start.speed_mps,
      climb_mps: 0,
      g: 1,
      aoa_deg: 0,
      sideslip_deg: 0,
      throttle: 0,
      afterburner: false,
      fuel_kg: jet.fuel_kg,
      fuel_flow_kgps: 0,
      mass_kg: 0,
      target: {
        alt_m: jet.start.alt_m,
        heading_deg: jet.start.heading_deg,
        speed_mps: jet.start.speed_mps,
      },
      waypoint: 0,
      contacts: [],
      surfaces: null,
    })),
  };
  atStart = { mode, scenario, state, trails: () => NO_TRAILS };
  return atStart;
}

export function momentAt(now: number): Moment | null {
  const replay = useReplay.getState();
  if (replay.recording !== null) {
    const { recording } = replay;
    const time = replayTime(replay, now);
    if (replay.isPlaying && time >= recording.end_s) replay.pause();
    const state = stateAt(recording, time);
    const { scenario } = recording.header;
    return { mode: "replay", scenario, state, trails: () => trailsAt(recording, state) };
  }
  const live = useLive.getState();
  if (live.scenario !== null) {
    const state = live.frames.sample(now);
    if (state === null) return startMoment(live.scenario, "live");
    return { mode: "live", scenario: live.scenario, state, trails: () => live.frames.trails };
  }
  const { scenario } = useSetup.getState();
  return scenario === null ? null : startMoment(scenario);
}

type Listener = (moment: Moment, now: number) => void;

const listeners = new Set<Listener>();
let moment: Moment | null = null;
let frame = 0;

function tick(now: number): void {
  frame = requestAnimationFrame(tick);
  moment = momentAt(now);
  if (moment !== null) for (const listener of listeners) listener(moment, now);
}

/** Call a function in every frame, always with the same moment as everybody else. */
export function onFrame(listener: Listener): () => void {
  listeners.add(listener);
  if (listeners.size === 1) frame = requestAnimationFrame(tick);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) cancelAnimationFrame(frame);
  };
}

/** The moment that is on the screen, for panels: 10 times a second. */
export function useMoment(): Moment | null {
  const [shown, setShown] = useState(moment);
  useEffect(() => {
    const timer = setInterval(() => setShown(moment), PANELS_EVERY_MS);
    return () => clearInterval(timer);
  }, []);
  return shown;
}

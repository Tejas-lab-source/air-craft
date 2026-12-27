// The clock of page 2 and of the spectator's map: what the map, the 3D view and the panels show.
import type { Scenario } from "../types";
import { useLive } from "./live";
import { Clock, NO_TRAILS, stateAtStart, useMomentOf, type Mode, type Moment } from "./moment";
import { replayTime, stateAt, trailsAt, useReplay } from "./replay";
import { useSetup } from "./setup";

export type { Mode, Moment };

let atStart: Moment | null = null;

export function startMoment(scenario: Scenario, mode: Mode = "setup"): Moment {
  if (atStart?.scenario !== scenario || atStart.mode !== mode) {
    const state = stateAtStart(scenario);
    atStart = { mode, scenario, state, playSpeed: 1, trails: () => NO_TRAILS };
  }
  return atStart;
}

export function momentAt(now: number): Moment | null {
  const replay = useReplay.getState();
  if (replay.recording !== null) {
    const { recording, speed } = replay;
    const time = replayTime(replay, now);
    if (replay.isPlaying && time >= recording.end_s) replay.pause();
    const state = stateAt(recording, time);
    const { scenario } = recording.header;
    const trails = () => trailsAt(recording, state);
    return { mode: "replay", scenario, state, playSpeed: speed, trails };
  }
  const { scenario, frames, status } = useLive.getState();
  if (scenario !== null) {
    const state = frames.sample(now);
    if (state === null) return startMoment(scenario, "live");
    const playSpeed = status?.speed ?? 1;
    return { mode: "live", scenario, state, playSpeed, trails: () => frames.trails };
  }
  const draft = useSetup.getState().scenario;
  return draft === null ? null : startMoment(draft);
}

export const mainClock = new Clock(momentAt);

export const useMoment = () => useMomentOf(mainClock);

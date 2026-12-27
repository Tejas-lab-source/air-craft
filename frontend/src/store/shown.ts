// What the panels tell about the run on the screen, live or replayed.
import { useShallow } from "zustand/react/shallow";
import type { RunEvent, RunRequest, RunResult, Scenario } from "../types";
import type { Mode } from "./clock";
import { NO_LEGS, type Legs } from "./fuel";
import { useLive } from "./live";
import { useReplay } from "./replay";

export interface Shown {
  mode: Mode;
  scenario: Scenario | null;
  pilots: RunRequest["pilots"];
  events: readonly RunEvent[];
  legs: Legs;
  result: RunResult | null;
}

const NOTHING: Pick<Shown, "pilots" | "events" | "legs" | "result"> = {
  pilots: {},
  events: [],
  legs: NO_LEGS,
  result: null,
};

export function useShown(): Shown {
  const recording = useReplay((state) => state.recording);
  const live = useLive(
    useShallow(({ scenario, run, events, legs }) => ({ scenario, run, events, legs })),
  );
  if (recording !== null) {
    const { header, events, legs, result } = recording;
    const { scenario, pilots } = header;
    return { mode: "replay", scenario, pilots, events, legs, result };
  }
  if (live.scenario === null) return { mode: "setup", scenario: null, ...NOTHING };
  return {
    mode: "live",
    scenario: live.scenario,
    pilots: live.run?.request.pilots ?? {},
    events: live.events,
    legs: live.legs,
    result: live.run?.result ?? null,
  };
}

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PRESET, snapshot } from "../testing";
import type { AircraftSnapshot, Snapshot } from "../types";
import { momentAt } from "./clock";
import { parseRecording, replayTime, stateAt, trailsAt, useReplay } from "./replay";

const HEADER = {
  type: "header", version: 1, run_id: "test", scenario: PRESET, seed: 1, afterburner: true,
  pilots: { A: { type: "rules" }, B: { type: "rules" } }, versions: {}, git_commit: null,
};
const EVENT = { type: "event", sim_time_s: 4, name: "waypoint_reached", aircraft: "A", waypoint: 0 };

/** Ten seconds in which jet A turns over north, rolls, and passes a waypoint at 4 s. */
const FLIGHT: Snapshot[] = Array.from({ length: 301 }, (_, i) => {
  const time = i / 30;
  const jet: Partial<AircraftSnapshot> = {
    lat: 14.6 + time * 0.002,
    lon: 87.2 + time * 0.0003,
    heading_deg: (350 + 2 * time) % 360,
    roll_deg: 30 * Math.sin(time),
    fuel_kg: 3000 - 0.5 * time,
    waypoint: time >= 4 ? 1 : 0,
  };
  return snapshot(time, jet);
});

function text(lines: unknown[]): string {
  return lines.map((line) => `${JSON.stringify(line)}\n`).join("");
}

describe("a replay", () => {
  const recording = parseRecording(text([HEADER, ...FLIGHT, EVENT]));

  it("shows exactly the recorded state at every recorded time", () => {
    for (const recorded of FLIGHT) expect(stateAt(recording, recorded.sim_time_s)).toEqual(recorded);
  });

  it("blends between two recorded states", () => {
    const jet = stateAt(recording, 100.5 / 30).aircraft[0]!;
    const [before, after] = [FLIGHT[100]!.aircraft[0]!, FLIGHT[101]!.aircraft[0]!];
    expect(jet.lat).toBeCloseTo((before.lat + after.lat) / 2, 9);
    expect(jet.roll_deg).toBeCloseTo((before.roll_deg + after.roll_deg) / 2, 2);
  });

  it("never shows a contact or a waypoint too early", () => {
    expect(stateAt(recording, 3.99).aircraft[0]!.waypoint).toBe(0);
    expect(stateAt(recording, 4).aircraft[0]!.waypoint).toBe(1);
  });

  it("ends the trail at the jet", () => {
    const state = stateAt(recording, 6.4);
    const line = trailsAt(recording, state).A[0]!;
    expect(line).toHaveLength(7 + 1); // one point for each second, and the jet
    expect(line.at(-1)).toEqual([state.aircraft[0]!.lon, state.aircraft[0]!.lat]);
  });

  it("knows the fuel of a leg, also when the recording was cut off", () => {
    expect(recording.result).toBeNull();
    expect(recording.legs.A).toHaveLength(1);
    expect(recording.legs.A[0]).toBeCloseTo(2, 6);
  });

  it("refuses an empty recording", () => {
    expect(() => parseRecording(text([HEADER]))).toThrow("empty or damaged");
  });
});

describe("the replay clock", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["performance"] });
    const recording = parseRecording(text([HEADER, ...FLIGHT]));
    useReplay.setState({ recording, isPlaying: true, speed: 1, time_s: 0, since: performance.now() });
  });
  afterEach(() => {
    useReplay.getState().close();
    vi.useRealTimers();
  });
  const time = () => replayTime(useReplay.getState());

  it("plays, changes speed, pauses and jumps without a leap", () => {
    vi.advanceTimersByTime(1000);
    expect(time()).toBeCloseTo(1);
    useReplay.getState().setSpeed(4);
    expect(time()).toBeCloseTo(1);
    vi.advanceTimersByTime(500);
    expect(time()).toBeCloseTo(3);
    useReplay.getState().pause();
    vi.advanceTimersByTime(5000);
    expect(time()).toBeCloseTo(3);
    useReplay.getState().jump(8);
    expect(time()).toBe(8);
    expect(momentAt(performance.now())!.state.sim_time_s).toBeCloseTo(8);
  });

  it("stops at the end and starts again from the beginning", () => {
    vi.advanceTimersByTime(60_000);
    expect(momentAt(performance.now())!.state).toEqual(FLIGHT.at(-1));
    expect(useReplay.getState().isPlaying).toBe(false);
    useReplay.getState().play();
    expect(time()).toBe(0);
  });

  it("jumps within a long recording at once", () => {
    const snapshots = Array.from({ length: 36_000 }, (_, i) => snapshot(i / 30)); // 20 minutes
    vi.useRealTimers();
    const start = performance.now();
    for (let i = 0; i < 1000; i++) stateAt({ snapshots }, (i * 7919) % 1200);
    expect((performance.now() - start) / 1000).toBeLessThan(1); // ms for each jump
  });
});

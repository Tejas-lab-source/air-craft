import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { heading } from "../panels/format";
import { LISTS, PRESET, fakeServer, snapshot } from "../testing";
import type { RunView } from "../types";
import { DELAY_MS, Frames, blendAngle } from "./frames";
import { legFuel, newLegs, updateLegs } from "./fuel";
import { useLive } from "./live";
import { useSetup } from "./setup";

describe("smooth movement", () => {
  it.each([
    [359, 1, 0.5, 0],
    [1, 359, 0.5, 0],
    [350, 20, 0.5, 5],
    [10, 350, 0.25, 5],
    [90, 180, 0.5, 135],
  ])("turns from %d to %d the short way", (from, to, part, expected) => {
    expect(blendAngle(from, to, part)).toBeCloseTo(expected, 6);
  });

  it("never shows a heading of 360", () => {
    expect(heading(359.6)).toBe("000");
    expect(heading(0.4)).toBe("000");
    expect(heading(7)).toBe("007");
  });

  it("draws a moment between two snapshots, also across north", () => {
    const frames = new Frames();
    frames.add(snapshot(0, { heading_deg: 358, lat: 14 }), 1000);
    frames.add(snapshot(0.033, { heading_deg: 2, lat: 15 }), 1100);
    const jet = frames.sample(1050 + DELAY_MS)![0]!;
    expect(jet.heading_deg % 360).toBeCloseTo(0, 6);
    expect(jet.lat).toBeCloseTo(14.5, 6);
    expect(frames.sample(99_999)![0]!.lat).toBe(15); // stays, and guesses nothing
  });

  it("leaves a gap in the trail after a lost connection", () => {
    const frames = new Frames();
    for (const time of [0, 1, 2]) frames.add(snapshot(time), time * 1000);
    frames.breakTrail();
    for (const time of [60, 61]) frames.add(snapshot(time), time * 1000);
    expect(frames.trails.A.map((line) => line.length)).toEqual([3, 2]);
  });
});

describe("fuel per leg", () => {
  it("is the difference between two tank readings", () => {
    let legs = newLegs(PRESET);
    const steps = [
      snapshot(0, { fuel_kg: 3000, waypoint: 0 }),
      snapshot(1, { fuel_kg: 2950, waypoint: 1 }),
      snapshot(2, { fuel_kg: 2930, waypoint: 1 }),
    ];
    legs = updateLegs(legs, steps[0]!, steps[1]!);
    legs = updateLegs(legs, steps[1]!, steps[2]!);
    const now = steps[2]!.aircraft[0]!;
    expect([0, 1, 2].map((i) => legFuel(legs.A, i, now, undefined))).toEqual([50, 20, null]);
  });

  it("says that it does not know what happened while the connection was lost", () => {
    const later = snapshot(300, { fuel_kg: 2900, waypoint: 2 });
    const legs = updateLegs(newLegs(PRESET), null, later);
    const now = later.aircraft[0]!;
    expect([0, 1, 2].map((i) => legFuel(legs.A, i, now, undefined))).toEqual([null, null, null]);
  });
});

class FakeSocket {
  static readonly OPEN = 1;
  static all: FakeSocket[] = [];
  readyState = 1;
  sent: string[] = [];
  onopen: () => void = () => {};
  onmessage: (event: { data: string }) => void = () => {};
  onclose: (event: { code: number }) => void = () => {};
  readonly url: string;
  constructor(url: string) {
    this.url = url;
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(text);
  }
  close() {
    this.readyState = 3;
  }
  say(message: unknown) {
    this.onmessage({ data: JSON.stringify(message) });
  }
}

const RUN: RunView = {
  run_id: "run-1",
  request: {
    scenario_id: "preset_4",
    seed: 7,
    speed: 2,
    pilots: { A: { type: "model", model_id: "waypoint-1" }, B: { type: "rules" } },
  },
  state: "running",
  speed: 2,
  slower_than_real_time: false,
  sim_time_s: 0,
  afterburner: false,
  error: null,
  result: null,
};
const STATUS = { type: "status", state: "running", speed: 2, slower_than_real_time: false };
const EVENT = { type: "event", sim_time_s: 1, name: "waypoint_reached", aircraft: "A", waypoint: 0 };

describe("connection to a run", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    localStorage.clear();
  });
  afterEach(() => {
    useLive.getState().leave();
    vi.useRealTimers();
  });

  it("connects again after it was lost, and does not repeat events", async () => {
    await useLive.getState().watch(RUN, PRESET);
    const first = FakeSocket.all[0]!;
    first.onopen();
    first.say(EVENT);
    first.say(STATUS);
    first.say(snapshot(1));
    expect(useLive.getState().connection).toBe("open");

    first.onclose({ code: 1006 });
    expect(useLive.getState().connection).toBe("reconnecting");
    expect(useLive.getState().latest).not.toBeNull(); // the last known state stays visible
    vi.advanceTimersByTime(500);
    FakeSocket.all[1]!.onclose({ code: 1006 }); // the second try fails as well
    vi.advanceTimersByTime(999);
    expect(FakeSocket.all).toHaveLength(2); // it waits longer each time
    vi.advanceTimersByTime(1);

    const third = FakeSocket.all[2]!;
    third.onopen();
    third.say(EVENT); // the server repeats everything
    third.say(snapshot(60));
    expect(useLive.getState().connection).toBe("open");
    expect(useLive.getState().events).toHaveLength(1);
    expect(useLive.getState().latest?.sim_time_s).toBe(60);
  });

  it("stops trying when the server does not know the run any more", async () => {
    await useLive.getState().watch(RUN, PRESET);
    FakeSocket.all[0]!.onclose({ code: 4404 });
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(1);
    expect(useLive.getState().connection).toBe("gone");
  });

  it("fetches the result when the run has ended, and stays disconnected", async () => {
    const result = { reason: "stopped", winner: null, aircraft: [] };
    fakeServer({ "GET /runs/run-1": () => ({ ...RUN, state: "stopped", result }) });
    await useLive.getState().watch(RUN, PRESET);
    FakeSocket.all[0]!.onopen();
    FakeSocket.all[0]!.say({ ...STATUS, state: "stopped" });
    await vi.waitFor(() => expect(useLive.getState().run?.result?.reason).toBe("stopped"));
    vi.advanceTimersByTime(60_000);
    expect(useLive.getState().connection).toBe("ended");
    expect(FakeSocket.all).toHaveLength(1);
  });

  it("finds the run again after a reload and shows its values", async () => {
    fakeServer({ ...LISTS, "GET /runs/run-1": () => RUN });
    localStorage.setItem("air-craft.run", "run-1");
    await useLive.getState().resume();
    expect(FakeSocket.all).toHaveLength(1);
    expect(useSetup.getState()).toMatchObject({
      seed: 7,
      pilots: { A: "model:waypoint-1", B: "rules" },
      baseId: "preset_4",
    });
  });
});

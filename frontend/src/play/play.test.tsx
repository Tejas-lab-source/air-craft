import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import keyboard from "../../../config/keyboard.v1.json";
import { fromLocal } from "../map2d/geo";
import { Play } from "../pages/Play";
import { RACE_KEY } from "../services/race";
import { useLive } from "../store/live";
import { ownPart, playerClock, usePlayer } from "../store/player";
import { useServer } from "../store/server";
import { LISTS, PRESET, fakeServer, snapshot } from "../testing";
import type { PlayerSnapshot, RunView } from "../types";
import { DelayMeter } from "./delay";
import { guideTo } from "./guide";
import { Keys } from "./keys";
import { dots } from "./Radar";
import { deadZone, readStick } from "./stick";

// Neither picture can be drawn without a graphics card.
vi.mock("../view3d/Picture", () => ({ Picture: () => null, PictureSettings: () => null }));
vi.mock("../map2d/BattleMap", () => ({ BattleMap: () => null }));

describe("keys", () => {
  const held = (...codes: string[]) => {
    const keys = new Keys(250);
    for (const code of codes) keys.press(code);
    return keys.assist(0.1);
  };

  it("bank to the side of the key, where positive is to the right", () => {
    expect(held("ArrowRight").bank_deg).toBe(keyboard.bank_deg);
    expect(held("KeyD").bank_deg).toBeGreaterThan(0);
    expect(held("ArrowLeft").bank_deg).toBe(-keyboard.bank_deg);
    expect(held("KeyA").bank_deg).toBeLessThan(0);
    expect(held("ArrowLeft", "ArrowRight").bank_deg).toBe(0);
  });

  it("climb with up and descend with down", () => {
    expect(held("ArrowUp").climb_mps).toBe(keyboard.climb_mps);
    expect(held("ArrowDown").climb_mps).toBe(-keyboard.climb_mps);
  });

  it("change the speed for as long as they are held, within the limits", () => {
    expect(held("KeyW").speed_mps).toBeCloseTo(250 + 0.1 * keyboard.speed_change_mps2);
    const keys = new Keys(250);
    keys.press("KeyS");
    for (let i = 0; i < 1000; i++) keys.assist(0.1);
    expect(keys.assist(0.1).speed_mps).toBe(keyboard.speed_min_mps);
  });

  it("ask for level flight when they are released, and keep the speed", () => {
    const keys = new Keys(250);
    for (const code of ["ArrowRight", "ArrowUp", "KeyW"]) keys.press(code);
    keys.assist(1);
    keys.releaseAll();
    expect(keys.assist(1)).toEqual({
      bank_deg: 0, climb_mps: 0, speed_mps: 250 + keyboard.speed_change_mps2,
    });
  });
});

describe("gamepad", () => {
  it("ignores a stick that rests near the middle, without a jump at the edge", () => {
    expect(deadZone(0.1, 0.12)).toBe(0);
    expect(deadZone(0.121, 0.12)).toBeCloseTo(0, 2);
    expect(deadZone(-1, 0.12)).toBe(-1);
  });

  it("rolls right with the stick to the right, and raises the nose when it is pulled back", () => {
    const button = (value: number) => ({ value, pressed: value > 0, touched: false });
    const buttons = Array.from({ length: 8 }, () => button(0));
    buttons[7] = button(1);
    const stick = readStick({ axes: [0.8, 0.5, 0, 0], buttons }, 0.1, 0.3, 0.5);
    expect(stick.roll).toBeGreaterThan(0.7);
    expect(stick.pitch).toBeGreaterThan(0.4); // back is positive on a gamepad
    expect(stick.throttle).toBeCloseTo(0.5);
  });
});

describe("guide and radar", () => {
  const jet = snapshot(0, { lat: 15, lon: 88, alt_m: 3000, heading_deg: 350 }).aircraft[0]!;

  it("shows the shorter turn, also across north", () => {
    const waypoint = { ...fromLocal(jet, 5000, 5000), alt_m: 3300 }; // to the north-east
    const guide = guideTo(jet, waypoint);
    expect(guide.turn_deg).toBeCloseTo(55, 0);
    expect(guide.distance_m).toBeCloseTo(7071, -2);
    expect(guide.up_m).toBe(300);
  });

  it("puts contacts where the nose points up", () => {
    const at = (heading: number, east: number, north: number) => {
      const contact = { id: "T1", source: "own", alt_m: 3000, age_s: 2, error_m: 100 } as const;
      const place = fromLocal(jet, east, north);
      return dots({ ...jet, heading_deg: heading, contacts: [{ ...contact, ...place }] }, 60_000)[0]!;
    };
    expect(at(0, 30_000, 0).x).toBeCloseTo(0.5, 2); // east is right when flying north
    expect(at(90, 30_000, 0).y).toBeCloseTo(0.5, 2); // and ahead when flying east
    expect(Math.hypot(at(0, 90_000, 0).x, at(0, 90_000, 0).y)).toBeCloseTo(1); // at the edge
    expect(at(0, 30_000, 0).age_s).toBe(2);
  });
});

it("measures the delay to the first picture that has the key in it", () => {
  const meter = new DelayMeter();
  meter.press(8, 1000, 0);
  meter.drawn({ input_seq: 7, roll_deg: 0 }, 1016); // an older command
  meter.drawn({ input_seq: 8, roll_deg: 0.1 }, 1050);
  meter.drawn({ input_seq: 9, roll_deg: 1.2 }, 1140);
  expect(meter.delays).toEqual({ picture: 50, movement: 140, count: 1 });
});

describe("the two halves", () => {
  const files = import.meta.glob<string>("../**/*.{ts,tsx}", {
    query: "?raw", import: "default", eager: true,
  });

  /** All files that a file uses, directly or through others. */
  function uses(start: string): Set<string> {
    const found = new Set<string>();
    const visit = (file: string) => {
      if (found.has(file)) return;
      found.add(file);
      for (const [, target] of files[file]!.matchAll(/from "(\.[^"]+)"/g)) {
        const path = new URL(target!, `http://x/src/play/${file}`).pathname.replace("/src/", "../");
        const name = [`${path}.ts`, `${path}.tsx`, `${path}/index.ts`].map((entry) =>
          entry.replace("../play/", "./"),
        );
        const next = name.find((entry) => entry in files);
        if (next) visit(next);
      }
    };
    visit(start);
    return found;
  }

  it("share no store: the player's code cannot even reach the spectator's data", () => {
    const spectator = ["../store/live.ts", "../store/clock.ts", "../store/replay.ts",
      "../store/shown.ts", "../map2d/BattleMap.tsx", "./SpectatorHalf.tsx"];
    for (const file of ["./PlayerHalf.tsx", "../store/player.ts", "../view3d/Scene.tsx"]) {
      const reached = uses(file);
      expect(reached.size).toBeGreaterThan(5);
      expect(spectator.filter((name) => reached.has(name))).toEqual([]);
    }
    // The check itself works: it does find the store in the other half.
    expect(uses("./SpectatorHalf.tsx").has("../store/live.ts")).toBe(true);
  });

  it("give the player only the own part of a scenario", () => {
    const own = ownPart(PRESET, "B");
    expect(own.aircraft.map((jet) => jet.id)).toEqual(["B"]);
    expect(Object.keys(own.task.courses)).toEqual(["B"]);
    expect(own.carriers).toEqual([]); // the ship of preset 4 belongs to jet A
    expect(JSON.stringify(own)).not.toContain("14.6"); // where jet A starts
  });
});

class FakeSocket {
  static readonly OPEN = 1;
  static all: FakeSocket[] = [];
  readyState = 1;
  sent: { type: string; bank_deg?: number }[] = [];
  onopen: () => void = () => {};
  onmessage: (event: { data: string }) => void = () => {};
  onclose: (event: { code: number }) => void = () => {};
  readonly url: string;
  constructor(url: string) {
    this.url = url;
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {
    this.readyState = 3;
  }
  say(message: unknown) {
    this.onmessage({ data: JSON.stringify(message) });
  }
}

const RUN: RunView = {
  run_id: "race-1",
  request: { scenario_id: "preset_4", seed: 1, speed: 1, pilots: {} },
  state: "waiting_for_player",
  speed: 1,
  slower_than_real_time: false,
  sim_time_s: 0,
  afterburner: true,
  error: null,
  result: null,
};

function playerState(time: number, lat: number): PlayerSnapshot {
  const { contacts, mass_kg: _, ...own } = snapshot(time, { lat }).aircraft[0]!;
  return { type: "player_state", version: 1, seq: 1, sim_time_s: time, own, contacts };
}

describe("a race", () => {
  const player = () => FakeSocket.all.find((socket) => socket.url.includes("view=player"))!;
  const spectator = () => FakeSocket.all.find((socket) => socket.url.includes("view=spectator"))!;

  beforeEach(async () => {
    vi.useFakeTimers();
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    localStorage.clear();
    fakeServer({ ...LISTS, "POST /runs": () => RUN, "GET /runs/race-1": () => RUN });
    useServer.setState({ state: "online" });
    usePlayer.setState(({ choice }) => ({ choice: { ...choice, scenarioId: "preset_4" } }));
    render(<Play />, { wrapper: MemoryRouter });
    await act(() => vi.advanceTimersByTimeAsync(50));
    fireEvent.click(screen.getByRole("button", { name: "Start race" }));
    await act(() => vi.advanceTimersByTimeAsync(200));
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  /** Until the race goes on: three seconds of countdown. */
  async function begin() {
    await act(() => vi.advanceTimersByTimeAsync(3100));
    act(() => player().onopen());
    act(() => player().say(playerState(0, 14.6)));
  }

  it("begins only after the countdown", async () => {
    expect(screen.getByText("3")).toBeTruthy();
    expect(player()).toBeUndefined(); // the server waits for this connection
    await begin();
    expect(usePlayer.getState().phase).toBe("racing");
    expect(player().url).toContain("aircraft=A");
  });

  it("releases every key and pauses when the window loses its focus", async () => {
    await begin();
    fireEvent.keyDown(window, { code: "ArrowRight" });
    expect(player().sent.at(-1)).toMatchObject({ type: "assist", bank_deg: 60 });
    act(() => void window.dispatchEvent(new Event("blur")));
    const [last, pause] = player().sent.slice(-2);
    expect(last).toMatchObject({ type: "assist", bank_deg: 0, climb_mps: 0 });
    expect(pause).toEqual({ type: "pause" });
    expect(screen.getByRole("alertdialog", { name: "Paused" })).toBeTruthy();

    // The key is still held down, but the page must not believe that.
    fireEvent.click(screen.getAllByRole("button", { name: "Resume" })[0]!);
    await act(() => vi.advanceTimersByTimeAsync(3200));
    const sent = player().sent;
    const resumed = sent.findIndex((command) => command.type === "resume");
    expect(resumed).toBeGreaterThan(0);
    const later = sent.slice(resumed + 1).filter((command) => command.type === "assist");
    expect(later.length).toBeGreaterThan(0);
    expect(later.every((command) => command.bank_deg === 0)).toBe(true);
  });

  it("pauses with a centred stick when the gamepad is unplugged", async () => {
    await begin();
    usePlayer.setState(({ choice }) => ({ choice: { ...choice, mode: "direct" } }));
    await act(() => vi.advanceTimersByTimeAsync(100)); // there is no gamepad in this test
    expect(usePlayer.getState().phase).toBe("paused");
    expect(screen.getByText("The gamepad is not connected any more.")).toBeTruthy();
    expect(player().sent.slice(-2)).toMatchObject([
      { type: "control", roll: 0, pitch: 0, yaw: 0 },
      { type: "pause" },
    ]);
    usePlayer.setState(({ choice }) => ({ choice: { ...choice, mode: "assisted" } }));
  });

  it("does not begin when the focus is lost during the countdown", async () => {
    act(() => void window.dispatchEvent(new Event("blur")));
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(usePlayer.getState().phase).toBe("paused");
    expect(player()).toBeUndefined();
  });

  it("never shows the player what only the spectator receives", async () => {
    await begin();
    act(() => spectator().onopen());
    act(() => spectator().say({ ...snapshot(50, { lat: 13.3333 }), sim_time_s: 50 }));
    act(() => player().say(playerState(1, 14.7)));
    expect(useLive.getState().frames.sample(1e9)?.aircraft).toHaveLength(2);

    await act(() => vi.advanceTimersByTimeAsync(300));
    const shown = playerClock.moment!;
    expect(shown.state.aircraft.map((jet) => jet.id)).toEqual(["A"]);
    expect(shown.state.sim_time_s).toBe(1);
    const all = JSON.stringify([shown.state, shown.scenario, usePlayer.getState().run]);
    expect(all).not.toContain("13.3333");
    expect(all).not.toContain('"B"');
  });

  it("ends when the player leaves the page", async () => {
    await begin();
    cleanup();
    await vi.advanceTimersByTimeAsync(10);
    const stopper = FakeSocket.all.at(-1)!;
    stopper.onopen();
    expect(stopper.sent).toEqual([{ type: "stop" }]);
    // If the page dies now, the next page still knows which race to end.
    expect(localStorage.getItem(RACE_KEY)).toBe("race-1");
    stopper.onclose({ code: 1000 });
    await vi.advanceTimersByTimeAsync(10);
    expect(localStorage.getItem(RACE_KEY)).toBeNull();
  });
});

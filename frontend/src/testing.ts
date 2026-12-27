// Shared by the tests: a real preset and a small server in place of the real one.
import { vi } from "vitest";
import preset4 from "../../scenarios/presets/preset_4.json";
import type { AircraftSnapshot, Scenario, ScenarioReport, Snapshot } from "./types";

export const PRESET = preset4 as unknown as Scenario;

export const VALID: ScenarioReport = { valid: true, errors: [], warnings: [] };

type Answer = (body: unknown) => unknown;

/** Answers by "METHOD /path". Everything that was asked is returned in `asked`. */
export function fakeServer(answers: Record<string, Answer>) {
  const asked: { route: string; body: unknown }[] = [];
  const reply = async (url: string, options: RequestInit) => {
    const route = `${options.method} ${new URL(url).pathname.replace("/api", "")}`;
    const body: unknown = options.body ? JSON.parse(options.body as string) : undefined;
    asked.push({ route, body });
    const answer = answers[route];
    if (!answer) throw new TypeError(`No answer for ${route}`); // like a server that is off
    return new Response(JSON.stringify(answer(body)), { status: 200 });
  };
  vi.stubGlobal("fetch", vi.fn(reply));
  return asked;
}

/** What the server answers when the page opens. */
export const LISTS: Record<string, Answer> = {
  "GET /scenarios": () => [{ id: "preset_4", name: PRESET.name, read_only: true }],
  "GET /scenarios/preset_4": () => ({ id: "preset_4", read_only: true, scenario: PRESET }),
  "GET /models": () => [],
  "POST /scenarios/validate": () => VALID,
};

export function snapshot(time: number, changes: Partial<AircraftSnapshot> = {}): Snapshot {
  return {
    type: "state",
    version: 1,
    seq: Math.round(time * 30),
    sim_time_s: time,
    aircraft: PRESET.aircraft.map((jet): AircraftSnapshot => ({
      id: jet.id,
      lat: jet.start.lat,
      lon: jet.start.lon,
      alt_m: 7000,
      heading_deg: jet.start.heading_deg,
      pitch_deg: 2,
      roll_deg: 0,
      speed_mps: 250,
      climb_mps: 0,
      g: 1,
      aoa_deg: 2,
      sideslip_deg: 0,
      throttle: 0.3,
      afterburner: false,
      fuel_kg: 3000,
      fuel_flow_kgps: 0.3,
      mass_kg: 11000,
      target: { alt_m: 7000, heading_deg: 90, speed_mps: 250 },
      waypoint: 0,
      contacts: [],
      surfaces: { aileron_deg: 0, elevator_deg: 0, rudder_deg: 0 },
      input_seq: null,
      ...(jet.id === "A" ? changes : {}),
    })),
  };
}

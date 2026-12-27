// One moment of a race, and a loop that shows it. Page 2 and the player of page 3 each have a loop
// of their own, so that nothing can pass from one to the other.
import { useEffect, useState } from "react";
import type { Scenario, Snapshot } from "../types";
import type { Trails } from "./frames";

export type Mode = "setup" | "live" | "replay" | "player";

export interface Moment {
  mode: Mode;
  scenario: Scenario;
  state: Snapshot;
  /** How many seconds of the race pass in one second. */
  playSpeed: number;
  trails(): Trails;
}

export const NO_TRAILS: Trails = { A: [], B: [] };
const PANELS_EVERY_MS = 100; // numbers that change faster cannot be read

/** Before a run, the jets stand at their start positions. */
export function stateAtStart(scenario: Scenario): Snapshot {
  return {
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
      input_seq: null,
    })),
  };
}

type Listener = (moment: Moment, now: number) => void;

/** Works out one moment in every frame and gives it to everybody who draws. */
export class Clock {
  /** The moment that is on the screen. */
  moment: Moment | null = null;
  private readonly listeners = new Set<Listener>();
  private readonly momentAt: (now: number) => Moment | null;
  private frame = 0;

  constructor(momentAt: (now: number) => Moment | null) {
    this.momentAt = momentAt;
  }

  /** Call a function in every frame, always with the same moment as everybody else. */
  onFrame(listener: Listener): () => void {
    this.listeners.add(listener);
    if (this.listeners.size === 1) this.frame = requestAnimationFrame(this.tick);
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size === 0) cancelAnimationFrame(this.frame);
    };
  }

  private readonly tick = (now: number) => {
    this.frame = requestAnimationFrame(this.tick);
    this.moment = this.momentAt(now);
    if (this.moment === null) return;
    for (const listener of this.listeners) listener(this.moment, now);
  };
}

/** The moment of a clock, for panels: 10 times a second. */
export function useMomentOf(clock: Clock): Moment | null {
  const [shown, setShown] = useState(clock.moment);
  useEffect(() => {
    const timer = setInterval(() => setShown(clock.moment), PANELS_EVERY_MS);
    const stop = clock.onFrame(() => {}); // the clock runs for the panels, even without a picture
    return () => {
      stop();
      clearInterval(timer);
    };
  }, [clock]);
  return shown;
}

import type { AircraftSnapshot, Scenario } from "../types";
import sensors from "../../../config/sensors.v1.json";
import { toLocal } from "../map2d/geo";
import { distanceText } from "../view3d/labels";
import { turnTo } from "./guide";

const SIZE = 46;
const RAD = Math.PI / 180;

export interface RadarDot {
  id: string;
  /** Right and up on the round radar, from -1 to 1. Up is where the nose points. */
  x: number;
  y: number;
  distance_m: number;
  age_s: number;
  source: "own" | "carrier";
}

/** Contacts as the player's sensors reported them. Too far ones stand at the edge. */
export function dots(jet: AircraftSnapshot, range_m: number): RadarDot[] {
  return jet.contacts.map((contact) => {
    const { east, north } = toLocal(jet, contact);
    const distance_m = Math.hypot(east, north);
    const turn = turnTo(jet, contact) * RAD;
    const part = Math.min(1, distance_m / range_m);
    const { id, age_s, source } = contact;
    return { id, age_s, source, distance_m, x: part * Math.sin(turn), y: part * Math.cos(turn) };
  });
}

export function Radar({ jet, scenario }: { jet: AircraftSnapshot; scenario: Scenario }) {
  const radar = scenario.aircraft[0]?.radar;
  if (!radar) return null;
  const range_km = radar.range_km * (radar.jammed ? sensors.jamming.range_factor : 1);
  const list = dots(jet, range_km * 1000);
  const half = Math.min(180, radar.fov_deg / 2) * RAD;
  const edge = (side: number) => `${side * SIZE * Math.sin(half)} ${-SIZE * Math.cos(half)}`;
  const isWide = half > Math.PI / 2 ? 1 : 0;
  return (
    <section className="radar" aria-label="Radar">
      <svg viewBox="-50 -50 100 100" aria-hidden="true">
        <circle r={SIZE} className="radar-back" />
        <path
          className="radar-cone"
          d={`M0 0L${edge(-1)}A${SIZE} ${SIZE} 0 ${isWide} 1 ${edge(1)}Z`}
        />
        <circle r={SIZE / 2} className="radar-ring" />
        <path className="radar-own" d="M0-4L3 4 0 2-3 4Z" />
        {list.map((dot) => (
          <g key={dot.id} transform={`translate(${dot.x * SIZE} ${-dot.y * SIZE})`}>
            {/* An old report fades, because the jet has moved on since then. */}
            <path className="radar-dot" d="M0-4L4 0 0 4-4 0Z" opacity={1 - dot.age_s / 14} />
          </g>
        ))}
      </svg>
      <p>
        <span>{jammedText(radar.jammed)}{range_km} km</span>
        {list.length === 0 && <b>No contact</b>}
        {list.map((dot) => (
          <b key={dot.id}>
            {dot.source === "own" ? "Radar" : "Ship"}: {distanceText(dot.distance_m)},{" "}
            {dot.age_s.toFixed(1)} s old
          </b>
        ))}
      </p>
    </section>
  );
}

const jammedText = (isJammed: boolean) => (isJammed ? "Jammed, " : "");

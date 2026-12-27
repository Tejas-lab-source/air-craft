import { bank, heading } from "../panels/format";
import type { AircraftSnapshot } from "../types";

/** Flight data over the picture. The mark shows where the nose points, so it needs the cockpit. */
export function Hud({ jet, isCockpit }: { jet: AircraftSnapshot; isCockpit: boolean }) {
  const climb = Math.round(jet.climb_mps);
  return (
    <div className="hud">
      <p className="hud-heading">
        <small>Heading</small>
        {heading(jet.heading_deg)}
      </p>
      <dl className="hud-left">
        <dt>Speed, m/s</dt>
        <dd>{Math.round(jet.speed_mps)}</dd>
        <dt>G</dt>
        <dd>{jet.g.toFixed(1)}</dd>
      </dl>
      {isCockpit && (
        <svg className="hud-mark" viewBox="-50 -20 100 40" aria-hidden="true">
          <path d="M-40 0h22l6 8 6-8M40 0H18l-6 8-6-8" />
          <circle r="1.6" />
        </svg>
      )}
      <dl className="hud-right">
        <dt>Height, m</dt>
        <dd>{Math.round(jet.alt_m).toLocaleString("en-US")}</dd>
        <dt>Climb, m/s</dt>
        <dd>{climb > 0 ? `+${climb}` : climb}</dd>
      </dl>
      <p className="hud-bottom">
        <span>
          <small>Bank</small> {bank(jet.roll_deg)}
        </span>
        <span>
          <small>Fuel, kg</small> {Math.round(jet.fuel_kg).toLocaleString("en-US")}
        </span>
      </p>
    </div>
  );
}

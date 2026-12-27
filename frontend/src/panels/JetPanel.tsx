import { useEffect, useState } from "react";
import { legFuel } from "../store/fuel";
import { useLive } from "../store/live";
import type { AircraftId, Snapshot } from "../types";
import { bank, heading } from "./format";

const REFRESH_MS = 100; // numbers that change faster cannot be read

/** The newest snapshot, 10 times a second instead of 30. */
export function useLatest(): Snapshot | null {
  const [snapshot, setSnapshot] = useState(() => useLive.getState().latest);
  useEffect(() => {
    const timer = setInterval(() => setSnapshot(useLive.getState().latest), REFRESH_MS);
    return () => clearInterval(timer);
  }, []);
  return snapshot;
}

function Value(props: { name: string; value: string; unit?: string }) {
  return (
    <div className="value">
      <dt>{props.name}</dt>
      <dd>
        {props.value}
        {props.unit !== undefined && <small> {props.unit}</small>}
      </dd>
    </div>
  );
}

const whole = (value: number) => Math.round(value).toLocaleString("en-US");

export function JetPanel({ id }: { id: AircraftId }) {
  const snapshot = useLatest();
  const scenario = useLive((state) => state.scenario);
  const run = useLive((state) => state.run);
  const legs = useLive((state) => state.legs[id]);
  const isOld = useLive((state) => state.connection === "reconnecting");
  const jet = snapshot?.aircraft.find((entry) => entry.id === id);
  const start = scenario?.aircraft.find((entry) => entry.id === id);
  const result = run?.result?.aircraft.find((entry) => entry.id === id);
  const pilot = run?.request.pilots[id];

  if (!scenario || !start) {
    return (
      <section className={`panel jet of-${id}`} aria-label={`Jet ${id}`}>
        <h2>Jet {id}</h2>
        <p className="hint">Live values appear here when a run starts.</p>
      </section>
    );
  }
  if (!jet) {
    return (
      <section className={`panel jet of-${id}`} aria-label={`Jet ${id}`}>
        <h2>Jet {id}</h2>
        <p className="hint loading">Waiting for the first data</p>
      </section>
    );
  }
  const total = legs.length;
  return (
    <section className={`panel jet of-${id}${isOld ? " old" : ""}`} aria-label={`Jet ${id}`}>
      <header>
        <h2>Jet {id}</h2>
        <span className="hint">{pilot?.type === "model" ? pilot.model_id : "Rules pilot"}</span>
        <span className="jet-progress">
          {jet.waypoint < total ? `To waypoint ${jet.waypoint + 1} of ${total}` : "Course finished"}
        </span>
      </header>
      <dl className="values">
        <Value name="Height" value={whole(jet.alt_m)} unit="m" />
        <Value name="Speed" value={whole(jet.speed_mps)} unit="m/s" />
        <Value name="Heading" value={`${heading(jet.heading_deg)}°`} />
        <Value name="Bank" value={bank(jet.roll_deg)} />
        <Value name="G" value={jet.g.toFixed(2)} />
        <Value name="Fuel left" value={whole(jet.fuel_kg)} unit="kg" />
        <Value name="Fuel flow" value={jet.fuel_flow_kgps.toFixed(2)} unit="kg/s" />
        <Value name="Afterburner" value={jet.afterburner ? "on" : "off"} />
      </dl>
      <div className="fuel-bar" role="img" aria-label={`${whole(jet.fuel_kg)} kg of fuel left`}>
        <i style={{ width: `${Math.min(100, (100 * jet.fuel_kg) / start.fuel_kg)}%` }} />
      </div>
      <table className="legs">
        <caption>Fuel per leg, kg</caption>
        <tbody>
          <tr>
            {legs.map((_, i) => (
              <th key={i} scope="col" className={i === jet.waypoint ? "now" : ""}>
                {i + 1}
              </th>
            ))}
          </tr>
          <tr>
            {legs.map((_, i) => (
              <td key={i} className={i === jet.waypoint ? "now" : ""}>
                {legFuel(legs, i, jet, result)?.toFixed(1) ?? "–"}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </section>
  );
}

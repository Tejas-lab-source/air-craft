// The spectator's side: the full map, with a connection of its own. The player's side never reads it.
import { useEffect, useState } from "react";
import { BattleMap } from "../map2d/BattleMap";
import { api, messageOf } from "../services/api";
import { useMoment } from "../store/clock";
import { useLive } from "../store/live";
import { AIRCRAFT_IDS } from "../types";

export function SpectatorMap({ runId }: { runId: string | null }) {
  const scenario = useLive((state) => state.scenario);
  const connection = useLive((state) => state.connection);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (runId === null) return;
    let isWanted = true;
    api
      .run(runId)
      .then(async (run) => {
        if (!isWanted) return;
        setError(null);
        await useLive.getState().watch(run, undefined, false);
      })
      .catch((reason: unknown) => isWanted && setError(messageOf(reason)));
    return () => {
      isWanted = false;
      useLive.getState().leave();
    };
  }, [runId]);

  if (runId === null || scenario === null) {
    return (
      <p className="panel spectator-empty hint">
        {error ?? "The map appears when a race begins."}
      </p>
    );
  }
  return (
    <div className="spectator-map">
      <BattleMap usesKeys={false} />
      {connection === "reconnecting" && (
        <p className="banner" role="alert">
          The map lost its connection. Trying again.
        </p>
      )}
      <Progress />
    </div>
  );
}

function Progress() {
  const moment = useMoment();
  if (moment?.mode !== "live") return null;
  return (
    <ul className="progress" aria-label="Progress of both jets">
      {AIRCRAFT_IDS.map((id) => {
        const jet = moment.state.aircraft.find((entry) => entry.id === id);
        const total = moment.scenario.task.courses[id]?.length ?? 0;
        if (!jet || total === 0) return null;
        return (
          <li key={id} className={`of-${id}`}>
            <b>Jet {id}</b>
            <span className="progress-bar">
              <i style={{ width: `${(100 * jet.waypoint) / total}%` }} />
            </span>
            <span>
              {jet.waypoint} of {total}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

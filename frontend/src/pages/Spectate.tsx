import { useSyncExternalStore } from "react";
import { SpectatorMap } from "../play/SpectatorHalf";
import { RACE_KEY } from "../services/race";

const listen = (onChange: () => void) => {
  window.addEventListener("storage", onChange); // another window has started a new race
  return () => window.removeEventListener("storage", onChange);
};

/** The map for a second window. It follows the race of page 3, also after a restart. */
export function Spectate() {
  const runId = useSyncExternalStore(listen, () => localStorage.getItem(RACE_KEY));
  return (
    <main className="spectate">
      <SpectatorMap runId={runId} />
    </main>
  );
}

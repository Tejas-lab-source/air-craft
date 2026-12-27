// The race of page 3 that this browser started last. Its second window finds it here.
import { stopRun } from "./live";

export const RACE_KEY = "air-craft.race";

export const hasLeftoverRace = () => localStorage.getItem(RACE_KEY) !== null;

/** End it, if it still goes on. A race whose page was closed waits for its player for ever, and the
 * server runs only one at a time. */
export async function endLeftoverRace(): Promise<void> {
  const id = localStorage.getItem(RACE_KEY);
  if (id === null) return;
  await stopRun(id);
  // Only now: a page that is being closed never gets here, and the next page must still find it.
  if (localStorage.getItem(RACE_KEY) === id) localStorage.removeItem(RACE_KEY);
}

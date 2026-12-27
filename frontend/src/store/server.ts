// Whether the server answers at all. Every page shows it.
import { create } from "zustand";
import { api } from "../services/api";

const ASK_EVERY_MS = 3000;

interface ServerState {
  state: "checking" | "online" | "offline";
  /** The training or evaluation that uses the computer now. */
  busy: string | null;
}

export const useServer = create<ServerState>()(() => ({ state: "checking", busy: null }));

/** Ask again and again until the returned function is called. */
export function watchServer(): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let isStopped = false;
  const ask = async () => {
    const next: ServerState = await api.health().then(
      ({ busy }) => ({ state: "online", busy }),
      () => ({ state: "offline", busy: null }),
    );
    if (isStopped) return;
    useServer.setState(next);
    timer = setTimeout(() => void ask(), ASK_EVERY_MS);
  };
  void ask();
  return () => {
    isStopped = true;
    clearTimeout(timer);
  };
}

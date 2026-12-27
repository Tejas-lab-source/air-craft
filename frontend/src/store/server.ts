// Whether the server answers at all. Every page shows it.
import { create } from "zustand";
import { api } from "../services/api";

const ASK_EVERY_MS = 3000;

export const useServer = create<{ state: "checking" | "online" | "offline" }>()(() => ({
  state: "checking",
}));

/** Ask again and again until the returned function is called. */
export function watchServer(): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let isStopped = false;
  const ask = async () => {
    const state = await api.health().then(
      () => "online" as const,
      () => "offline" as const,
    );
    if (isStopped) return;
    useServer.setState({ state });
    timer = setTimeout(() => void ask(), ASK_EVERY_MS);
  };
  void ask();
  return () => {
    isStopped = true;
    clearTimeout(timer);
  };
}

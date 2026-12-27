import { useCallback, useEffect, useState } from "react";
import { messageOf } from "../services/api";
import { useServer } from "../store/server";

export interface Fetched<T> {
  data: T | null;
  error: string | null;
  reload(): Promise<void>;
}

/** Load something from the server, and again every `everyMs`. `load` must not change by itself. */
export function useFetched<T>(load: () => Promise<T>, everyMs?: number): Fetched<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const server = useServer((state) => state.state);

  const reload = useCallback(async () => {
    try {
      setData(await load());
      setError(null);
    } catch (reason) {
      setError(messageOf(reason));
    }
  }, [load]);

  useEffect(() => {
    if (server === "offline") return; // again when it is back
    const first = setTimeout(() => void reload(), 0);
    const timer = everyMs === undefined ? undefined : setInterval(() => void reload(), everyMs);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [reload, everyMs, server]);

  return { data, error, reload };
}

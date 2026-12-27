import { useServer } from "../store/server";

/** The same words on every page when the server is away. */
export function ServerBanner() {
  const isOffline = useServer((state) => state.state === "offline");
  if (!isOffline) return null;
  return (
    <p className="banner" role="alert">
      The server does not answer. Start it with start.cmd. This page connects by itself.
    </p>
  );
}

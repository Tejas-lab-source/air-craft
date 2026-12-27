import { useEffect } from "react";
import { BattleMap } from "../map2d/BattleMap";
import { EventList } from "../panels/EventList";
import { JetPanel } from "../panels/JetPanel";
import { RunControls } from "../panels/RunControls";
import { SetupPanel } from "../panels/SetupPanel";
import { useLive } from "../store/live";
import { useServer } from "../store/server";
import { useSetup } from "../store/setup";
import { View3DSpace } from "../view3d/View3DSpace";

export function Simulate() {
  const server = useServer((state) => state.state);
  const connection = useLive((state) => state.connection);

  // Again whenever the server comes back.
  useEffect(() => {
    if (server !== "online") return;
    // A run that goes on comes first, because the form then shows its values.
    void useLive
      .getState()
      .resume()
      .then(() => useSetup.getState().loadLists());
  }, [server]);

  return (
    <main className="simulate">
      <Banner server={server} connection={connection} />
      <BattleMap />
      <View3DSpace />
      <SetupPanel />
      <div className="readouts">
        <JetPanel id="A" />
        <JetPanel id="B" />
        <EventList />
      </div>
      <RunControls />
    </main>
  );
}

function Banner(props: { server: string; connection: string }) {
  if (props.connection === "reconnecting") {
    return (
      <p className="banner" role="alert">
        Connection lost. The run goes on without this page. Trying to connect again.
      </p>
    );
  }
  if (props.server === "offline") {
    return (
      <p className="banner" role="alert">
        The server does not answer. Start it with start.cmd. This page connects by itself.
      </p>
    );
  }
  return null;
}

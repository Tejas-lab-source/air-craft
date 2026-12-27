import { useEffect } from "react";
import { BattleMap } from "../map2d/BattleMap";
import { EventList } from "../panels/EventList";
import { JetPanel } from "../panels/JetPanel";
import { RunControls } from "../panels/RunControls";
import { SetupPanel } from "../panels/SetupPanel";
import { useLive } from "../store/live";
import { useServer } from "../store/server";
import { useSetup } from "../store/setup";
import { useReplay } from "../store/replay";
import { useView } from "../store/view";
import { ReplayPanel } from "../panels/ReplayPanel";
import { View3D } from "../view3d/View3D";

export function Simulate() {
  const server = useServer((state) => state.state);
  const connection = useLive((state) => state.connection);
  const isReplay = useReplay((state) => state.recording !== null);
  const is3dOpen = useView((state) => state.is3dOpen);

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
    <main className={is3dOpen ? "simulate" : "simulate simulate-flat"}>
      <Banner server={server} connection={connection} />
      <BattleMap />
      <View3D />
      {isReplay ? <ReplayPanel /> : <SetupPanel />}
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

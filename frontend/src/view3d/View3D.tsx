import { useEffect } from "react";
import { mainClock, useMoment } from "../store/clock";
import { useReplay } from "../store/replay";
import { useSetup } from "../store/setup";
import { useShown } from "../store/shown";
import { CAMERAS, useView } from "../store/view";
import { AIRCRAFT_IDS } from "../types";
import { CAMERA_NAMES } from "./cameras";
import { Hud } from "./Hud";
import { Picture, PictureSettings } from "./Picture";

export function View3D() {
  const { is3dOpen, camera, follow } = useView();
  const shown = useShown().scenario;
  const draft = useSetup((state) => state.scenario);
  const scenario = shown ?? draft;
  const jet = useMoment()?.state.aircraft.find((entry) => entry.id === follow);
  useShortcuts();

  if (!is3dOpen) {
    return (
      <section className="panel view3d view3d-closed" aria-label="3D view">
        <button type="button" onClick={() => useView.setState({ is3dOpen: true })}>
          Open 3D view
        </button>
      </section>
    );
  }
  return (
    <section className="panel view3d" aria-label="3D view">
      <Toolbar />
      <div className="view3d-picture">
        {scenario === null ? (
          <p className="cover hint">The 3D view needs a scenario.</p>
        ) : (
          <Picture scenario={scenario} clock={mainClock} camera={camera} follow={follow} />
        )}
        {camera === "cockpit" && jet && <Hud jet={jet} isCockpit />}
      </div>
    </section>
  );
}

function Toolbar() {
  const { camera, follow } = useView();
  return (
    <div className="view3d-tools">
      <div className="choice" role="group" aria-label="Jet to follow">
        {AIRCRAFT_IDS.map((id) => (
          <button
            key={id}
            type="button"
            className={`of-${id}`}
            aria-pressed={follow === id}
            title="Follow this jet (F changes it)"
            onClick={() => useView.setState({ follow: id })}
          >
            {id}
          </button>
        ))}
      </div>
      <div className="choice" role="group" aria-label="Camera">
        {CAMERAS.map((kind, i) => (
          <button
            key={kind}
            type="button"
            aria-pressed={camera === kind}
            title={`Key ${i + 1}`}
            onClick={() => useView.setState({ camera: kind })}
          >
            {CAMERA_NAMES[kind]}
          </button>
        ))}
      </div>
      <details className="view3d-more">
        <summary>View settings</summary>
        <div>
          <PictureSettings />
          <button type="button" onClick={() => useView.setState({ is3dOpen: false })}>
            Close 3D view
          </button>
        </div>
      </details>
    </div>
  );
}

/** Keys 1 to 6 choose a camera, F the other jet, and Space plays or pauses a replay. */
function useShortcuts(): void {
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const target = event.target as HTMLElement;
      const isSlider = target instanceof HTMLInputElement && target.type === "range";
      const isForm = target.closest("input, select, textarea") !== null && !isSlider;
      if (isForm) return; // the keys belong to what is typed there
      const isButton = target.closest("button, summary") !== null; // Space presses it already
      const camera = CAMERAS[Number(event.key) - 1];
      if (camera !== undefined) useView.setState({ camera });
      else if (event.key.toLowerCase() === "f") {
        useView.setState(({ follow }) => ({ follow: follow === "A" ? "B" : "A" }));
      } else if (event.key === " " && !isButton) {
        const { recording, isPlaying, play, pause } = useReplay.getState();
        if (recording === null) return;
        event.preventDefault();
        if (isPlaying) pause();
        else play();
      }
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}


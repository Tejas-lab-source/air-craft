import { Canvas } from "@react-three/fiber";
import { Component, useEffect, useRef, useState, type ReactNode } from "react";
import { onFrame } from "../store/clock";
import { useReplay } from "../store/replay";
import { useSetup } from "../store/setup";
import { useShown } from "../store/shown";
import { CAMERAS, useView } from "../store/view";
import { AIRCRAFT_IDS } from "../types";
import { CAMERA_NAMES } from "./cameras";
import { Hud } from "./Hud";
import { Scene } from "./Scene";

export function View3D() {
  const { is3dOpen, camera, quality, showFps } = useView();
  const shown = useShown().scenario;
  const draft = useSetup((state) => state.scenario);
  const scenario = shown ?? draft;
  const labels = useRef<HTMLDivElement>(null);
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
  const isHigh = quality === "high";
  return (
    <section className="panel view3d" aria-label="3D view">
      <Toolbar />
      <div className="view3d-picture">
        {scenario === null ? (
          <p className="cover hint">The 3D view needs a scenario.</p>
        ) : (
          // Smoother edges can only be chosen when the canvas is made, so a change makes a new one.
          <Guard key={quality}>
            <Canvas
              flat
              frameloop="never"
              dpr={isHigh ? [1, 2] : 0.75}
              gl={{
                antialias: isHigh,
                // From 0.3 m in the cockpit to the horizon needs more depth than usual.
                logarithmicDepthBuffer: true,
                // Asks a laptop with two graphics cards for the fast one.
                powerPreference: "high-performance",
              }}
              camera={{ near: 0.3, far: 2_000_000, fov: 50 }}
            >
              <Scene scenario={scenario} labels={labels} />
            </Canvas>
          </Guard>
        )}
        <div ref={labels} className="labels" />
        {camera === "cockpit" && <Hud />}
        {showFps && <FrameRate />}
      </div>
    </section>
  );
}

function Toolbar() {
  const { camera, follow, quality, showFps } = useView();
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
          <label className="check">
            <input
              type="checkbox"
              checked={quality === "high"}
              onChange={(event) =>
                useView.setState({ quality: event.target.checked ? "high" : "low" })
              }
            />
            High quality
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={showFps}
              onChange={(event) => useView.setState({ showFps: event.target.checked })}
            />
            Frames per second
          </label>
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

/** Counts pictures for half a second at a time. */
function FrameRate() {
  const [text, setText] = useState("–");
  useEffect(() => {
    let count = 0;
    let since = performance.now();
    return onFrame((_, now) => {
      count += 1;
      if (now - since < 500) return;
      setText(String(Math.round((count * 1000) / (now - since))));
      count = 0;
      since = now;
    });
  }, []);
  return <output className="fps">{text} pictures per second</output>;
}

/** Without WebGL, only this part of the page fails. */
class Guard extends Component<{ children: ReactNode }, { error: string | null }> {
  override state = { error: null as string | null };

  static getDerivedStateFromError(error: unknown) {
    return { error: String(error) };
  }

  override render() {
    if (this.state.error === null) return this.props.children;
    return (
      <p className="cover error-text">
        The 3D view cannot start here. The map still works. ({this.state.error})
      </p>
    );
  }
}

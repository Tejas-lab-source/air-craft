// The 3D picture itself. Page 2 and the player of page 3 both use it, each with its own clock.
import { Canvas } from "@react-three/fiber";
import { Component, useEffect, useRef, useState, type ReactNode } from "react";
import type { Clock } from "../store/moment";
import { useView } from "../store/view";
import { Scene, type SceneProps } from "./Scene";

export function Picture(props: SceneProps) {
  const quality = useView((state) => state.quality);
  const showFps = useView((state) => state.showFps);
  const labels = useRef<HTMLDivElement>(null);
  const isHigh = quality === "high";
  return (
    <>
      {/* Smoother edges can only be chosen when the canvas is made, so a change makes a new one. */}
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
          <Scene {...props} labels={labels} />
        </Canvas>
      </Guard>
      <div ref={labels} className="labels" />
      {showFps && <FrameRate clock={props.clock} />}
    </>
  );
}

export function PictureSettings() {
  const { quality, showFps } = useView();
  return (
    <>
      <label className="check">
        <input
          type="checkbox"
          checked={quality === "high"}
          onChange={(event) => useView.setState({ quality: event.target.checked ? "high" : "low" })}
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
    </>
  );
}

/** Counts pictures for half a second at a time. */
function FrameRate({ clock }: { clock: Clock }) {
  const [text, setText] = useState("–");
  useEffect(() => {
    let count = 0;
    let since = performance.now();
    return clock.onFrame((_, now) => {
      count += 1;
      if (now - since < 500) return;
      setText(String(Math.round((count * 1000) / (now - since))));
      count = 0;
      since = now;
    });
  }, [clock]);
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

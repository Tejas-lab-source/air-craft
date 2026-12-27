// The picture behind the first lines of the start page. A still picture of the same scene is there
// at once. The 3D scene covers it when it is ready, and never does if the browser has no 3D.
import { Component, lazy, Suspense, useState, useSyncExternalStore, type ReactNode } from "react";
import still from "./hero.webp";

const HeroScene = lazy(() => import("./HeroScene"));

const LESS_MOTION = "(prefers-reduced-motion: reduce)";

function watchMotion(onChange: () => void): () => void {
  const query = window.matchMedia(LESS_MOTION);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

export function Hero() {
  const [isReady, setIsReady] = useState(false);
  const wantsLess = useSyncExternalStore(watchMotion, () => window.matchMedia(LESS_MOTION).matches);
  return (
    <div className="hero-picture" aria-hidden="true">
      <img src={still} alt="" />
      <div className={isReady ? "hero-3d hero-ready" : "hero-3d"}>
        <Quiet>
          <Suspense>
            <HeroScene isMoving={!wantsLess} onReady={() => setIsReady(true)} />
          </Suspense>
        </Quiet>
      </div>
    </div>
  );
}

/** The 3D scene is only decoration here, so when it fails, the still picture is enough. */
class Quiet extends Component<{ children: ReactNode }, { hasFailed: boolean }> {
  override state = { hasFailed: false };

  static getDerivedStateFromError() {
    return { hasFailed: true };
  }

  override render() {
    return this.state.hasFailed ? null : this.props.children;
  }
}

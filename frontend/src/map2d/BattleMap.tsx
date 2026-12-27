import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { useLive } from "../store/live";
import { useSetup } from "../store/setup";
import { jetsAtStart, moveMarker, type MapView } from "./content";
import type { Point } from "./geo";
import { MapScene } from "./scene";

const SHAPES_EVERY_MS = 100;

/** What the map shows now: the setup, or the run 67 ms ago. */
function currentView(now: number): MapView | null {
  const live = useLive.getState();
  if (live.scenario === null) {
    const { scenario } = useSetup.getState();
    if (scenario === null) return null;
    return { scenario, jets: jetsAtStart(scenario), trails: { A: [], B: [] }, locked: false };
  }
  const jets = live.frames.sample(now) ?? jetsAtStart(live.scenario);
  return { scenario: live.scenario, jets, trails: live.frames.trails, locked: true };
}

export function BattleMap() {
  const container = useRef<HTMLDivElement>(null);
  const scene = useRef<MapScene | null>(null);
  const pointer = useRef<HTMLSpanElement>(null);
  const [canDraw] = useState(() => document.createElement("canvas").getContext("webgl2") !== null);
  const loads = useSetup((state) => state.loads);
  const runScenario = useLive((state) => state.scenario);

  useEffect(() => {
    const showPointer = ({ lat, lon }: Point) => {
      if (pointer.current) pointer.current.textContent = `lat ${lat.toFixed(3)}  lon ${lon.toFixed(3)}`;
    };
    if (!canDraw) return;
    const map = new MapScene(
      container.current!,
      (marker, to) => useSetup.getState().change((scenario) => moveMarker(scenario, marker, to)),
      showPointer,
    );
    scene.current = map;

    // Outside React, because this happens at every frame.
    let frame = 0;
    let lastShapes = 0;
    let lastSetup: unknown = null;
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      const isLive = useLive.getState().scenario !== null;
      const setup = useSetup.getState().scenario;
      if (!isLive && setup === lastSetup) return; // nothing has changed
      lastSetup = isLive ? null : setup;
      const view = currentView(now);
      if (view === null) return;
      map.drawMarkers(view);
      if (!isLive || now - lastShapes > SHAPES_EVERY_MS) {
        lastShapes = now;
        map.drawShapes(view);
      }
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      scene.current = null;
      map.destroy();
    };
  }, [canDraw]);

  // Go to the battle area when another scenario is loaded, but not while the user edits it.
  useEffect(() => {
    const area = (runScenario ?? useSetup.getState().scenario)?.map;
    if (area) scene.current?.showArea(area);
  }, [loads, runScenario]);

  const showArea = () => {
    const area = (useLive.getState().scenario ?? useSetup.getState().scenario)?.map;
    if (area) scene.current?.showArea(area);
  };

  return (
    <section className="panel map" aria-label="2D map">
      <div ref={container} className="map-canvas" />
      {!canDraw && (
        <p className="cover error-text">
          The map needs WebGL 2, which this browser does not offer. Try another browser.
        </p>
      )}
      <div className="map-tools">
        <button type="button" onClick={showArea}>
          Battle area
        </button>
        <button type="button" onClick={() => scene.current?.showBay()}>
          Whole bay
        </button>
      </div>
      <span ref={pointer} className="map-pointer" />
      <Legend />
    </section>
  );
}

function Legend() {
  return (
    <ul className="map-legend">
      <li>
        <i className="key-jet" /> True position
      </li>
      <li>
        <i className="key-contact" /> Contact, seen by the other jet
      </li>
      <li>
        <i className="key-radar" /> Jet radar
      </li>
      <li>
        <i className="key-ship" /> Ship radar
      </li>
      <li>
        <i className="key-link" /> Ship data link
      </li>
    </ul>
  );
}

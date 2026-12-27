import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { mainClock, type Moment } from "../store/clock";
import { NO_TRAILS } from "../store/moment";
import { useSetup } from "../store/setup";
import { useShown } from "../store/shown";
import { moveMarker, type MapView } from "./content";
import type { Point } from "./geo";
import { MapScene } from "./scene";

const SHAPES_EVERY_MS = 100;

/** With `usesKeys` off, the arrow keys belong to the player and never move the map. */
export function BattleMap({ usesKeys = true }: { usesKeys?: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const scene = useRef<MapScene | null>(null);
  const pointer = useRef<HTMLSpanElement>(null);
  const [canDraw] = useState(() => document.createElement("canvas").getContext("webgl2") !== null);
  const loads = useSetup((state) => state.loads);
  const runScenario = useShown().scenario;

  useEffect(() => {
    const showPointer = ({ lat, lon }: Point) => {
      if (pointer.current) pointer.current.textContent = `lat ${lat.toFixed(3)}  lon ${lon.toFixed(3)}`;
    };
    if (!canDraw) return;
    const map = new MapScene(
      container.current!,
      (marker, to) => useSetup.getState().change((scenario) => moveMarker(scenario, marker, to)),
      showPointer,
      usesKeys,
    );
    scene.current = map;

    // Outside React, because this happens at every frame.
    let last: Moment | null = null;
    let lastShapes = 0;
    const stop = mainClock.onFrame((moment, now) => {
      const isSame = last?.scenario === moment.scenario && last.state === moment.state;
      if (isSame && last?.mode === moment.mode) return;
      const isNew = last?.mode !== moment.mode || moment.mode === "setup";
      const isDue = isNew || now - lastShapes > SHAPES_EVERY_MS;
      const { scenario, state } = moment;
      const view: MapView = {
        scenario,
        jets: state.aircraft,
        trails: isDue ? moment.trails() : NO_TRAILS,
        locked: moment.mode !== "setup",
      };
      map.drawMarkers(view);
      if (!isDue) return; // `last` stays, so a pause still gets its final picture
      last = moment;
      lastShapes = now;
      map.drawShapes(view);
    });
    return () => {
      stop();
      scene.current = null;
      map.destroy();
    };
  }, [canDraw, usesKeys]);

  // Go to the battle area when another scenario is loaded, but not while the user edits it.
  useEffect(() => {
    const area = (runScenario ?? useSetup.getState().scenario)?.map;
    if (area) scene.current?.showArea(area);
  }, [loads, runScenario]);

  const showArea = () => {
    const area = (runScenario ?? useSetup.getState().scenario)?.map;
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

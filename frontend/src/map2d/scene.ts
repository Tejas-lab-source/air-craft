// The real map. It draws what content.ts lists and reports what the user drags.
import {
  LngLatBounds,
  Map as MapLibre,
  Marker,
  ScaleControl,
  setWorkerUrl,
  type GeoJSONSource,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { Scenario } from "../types";
import { markers, shapes, type MapView, type MarkerView } from "./content";
import { corners, type Point } from "./geo";
import { STYLE } from "./style";

setWorkerUrl(workerUrl); // Vite moves files, so MapLibre cannot find its worker by itself

const JET = "M12 1.5l1.7 7.5 8.3 6v2.2l-8.3-2-.6 4.8 2.9 2v1.5L12 22.6l-4 .9V22l2.9-2-.6-4.8-8.3 2V15l8.3-6z";
const BAY = new LngLatBounds([77.5, 4], [99.5, 23.5]);

export type OnDrag = (marker: MarkerView, to: Point) => void;

interface Shown {
  marker: Marker;
  view: MarkerView;
  element: HTMLElement;
}

export class MapScene {
  private readonly map: MapLibre;
  private readonly shown = new Map<string, Shown>();
  private readonly onDrag: OnDrag;
  private dragged: string | null = null;
  private view: MapView | null = null;

  constructor(
    container: HTMLElement,
    onDrag: OnDrag,
    onPointer: (at: Point) => void,
    usesKeys: boolean,
  ) {
    this.onDrag = onDrag;
    this.map = new MapLibre({
      container,
      style: STYLE,
      bounds: BAY,
      minZoom: 3,
      maxZoom: 13,
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
      renderWorldCopies: false,
      keyboard: usesKeys,
      attributionControl: { compact: false },
    });
    this.map.touchZoomRotate.disableRotation();
    if (usesKeys) this.map.keyboard.disableRotation();
    this.map.addControl(new ScaleControl({ unit: "metric", maxWidth: 120 }), "bottom-left");
    this.map.on("mousemove", ({ lngLat }) => onPointer({ lat: lngLat.lat, lon: lngLat.lng }));
    this.map.once("load", () => this.view && this.drawShapes(this.view));
  }

  destroy(): void {
    this.map.remove();
  }

  showArea(area: Scenario["map"]): void {
    const bounds = new LngLatBounds();
    for (const corner of corners(area)) bounds.extend([corner.lon, corner.lat]);
    this.map.fitBounds(bounds, { padding: { top: 48, bottom: 32, left: 24, right: 24 }, duration: 500 });
  }

  showBay(): void {
    this.map.fitBounds(BAY, { padding: 10, duration: 500 });
  }

  /** Positions of jets, contacts, handles and waypoints. Cheap enough for every frame. */
  drawMarkers(view: MapView): void {
    this.view = view;
    const wanted = markers(view);
    const keys = new Set(wanted.map((marker) => marker.key));
    for (const [key, old] of this.shown) {
      if (keys.has(key)) continue;
      old.marker.remove();
      this.shown.delete(key);
    }
    for (const marker of wanted) this.drawMarker(marker);
  }

  /** Areas and lines. */
  drawShapes(view: MapView): void {
    this.view = view;
    this.map.getSource<GeoJSONSource>("shapes")?.setData(shapes(view));
  }

  private drawMarker(view: MarkerView): void {
    let shown = this.shown.get(view.key);
    if (!shown) {
      const element = document.createElement("div");
      const marker = new Marker({ element, anchor: "center" })
        .setLngLat([view.lon, view.lat])
        .addTo(this.map);
      shown = { marker, view, element };
      this.shown.set(view.key, shown);
      fill(element, view);
      this.listen(shown);
    } else if (looksDifferent(shown.view, view)) {
      fill(shown.element, view);
    }
    const { marker, element } = shown;
    marker.setDraggable(view.path !== undefined);
    if (this.dragged !== view.key) marker.setLngLat([view.lon, view.lat]);
    if (view.heading_deg !== undefined) {
      const icon = element.querySelector<SVGElement>("svg");
      if (icon) icon.style.transform = `rotate(${view.heading_deg}deg)`;
    }
    shown.view = view;
  }

  private listen(shown: Shown): void {
    const key = shown.view.key;
    shown.marker.on("dragstart", () => {
      this.dragged = key;
    });
    shown.marker.on("drag", () => {
      const { lat, lng } = shown.marker.getLngLat();
      this.onDrag(shown.view, { lat, lon: lng });
    });
    shown.marker.on("dragend", () => {
      this.dragged = null;
      if (this.view) this.drawMarkers(this.view); // puts a handle back on its circle or corner
    });
  }
}

function looksDifferent(a: MarkerView, b: MarkerView): boolean {
  return (
    a.label !== b.label ||
    a.title !== b.title ||
    a.isDone !== b.isDone ||
    a.isNext !== b.isNext ||
    a.path !== b.path
  );
}

function fill(element: HTMLElement, view: MarkerView): void {
  // MapLibre has classes of its own on this element, so only ours are changed.
  for (const name of [...element.classList]) {
    if (name.startsWith("mark")) element.classList.remove(name);
  }
  element.classList.add("mark", `mark-${view.kind}`, `mark-of-${view.owner ?? "none"}`);
  if (view.isDone) element.classList.add("mark-done");
  if (view.isNext) element.classList.add("mark-next");
  if (view.path !== undefined) element.classList.add("mark-free");
  element.title = view.title;
  element.dataset.key = view.key;
  element.replaceChildren();
  if (view.kind === "jet") {
    element.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${JET}"/></svg>`;
  }
  if (view.label !== "") {
    const label = document.createElement("span");
    label.textContent = view.label;
    element.append(label);
  }
}

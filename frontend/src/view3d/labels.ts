// Small labels over the 3D picture. A real jet is invisible at 100 km, so it gets a marker of a
// fixed size. The jet itself is never drawn larger than it is.
import { Vector3, type PerspectiveCamera } from "three";
import type { AircraftId } from "../types";

export interface Label {
  key: string;
  kind: "jet" | "contact" | "waypoint" | "ship";
  owner: AircraftId | null;
  /** In metres from the followed jet. */
  position: Vector3;
  text: string;
  isDone?: boolean;
  /** Size of the real thing. A jet's marker disappears when the jet can be seen well enough. */
  size_m: number;
}

const VISIBLE_PX = 22;
const seen = new Vector3();

export function distanceText(metres: number): string {
  if (metres < 1000) return `${Math.round(metres / 10) * 10} m`;
  return `${(metres / 1000).toFixed(metres < 10_000 ? 1 : 0)} km`;
}

/** Where a label belongs on the screen in pixels, or null when it must not be shown. */
export function project(
  label: Pick<Label, "kind" | "position" | "size_m">,
  camera: PerspectiveCamera,
  width: number,
  height: number,
): { x: number; y: number } | null {
  seen.copy(label.position).applyMatrix4(camera.matrixWorldInverse);
  if (seen.z >= 0) return null; // behind the camera
  const pixels = (label.size_m * height) / (2 * -seen.z * Math.tan((camera.fov * Math.PI) / 360));
  if (label.kind === "jet" && pixels > VISIBLE_PX) return null;
  seen.applyMatrix4(camera.projectionMatrix);
  if (Math.abs(seen.x) > 1 || Math.abs(seen.y) > 1) return null;
  return { x: ((seen.x + 1) / 2) * width, y: ((1 - seen.y) / 2) * height };
}

type Placed = Label & { x: number; y: number };

/** Where to draw each label. When two would be written over each other, the one that comes later in
 * the list keeps its mark and loses its text. */
export function layOut(
  labels: Label[],
  camera: PerspectiveCamera,
  width: number,
  height: number,
): Placed[] {
  const placed: Placed[] = [];
  for (const label of labels) {
    const at = project(label, camera, width, height);
    if (at === null) continue;
    const isCovered = placed.some((other) => {
      const [left, distance] = at.x < other.x ? [label, other.x - at.x] : [other, at.x - other.x];
      return Math.abs(at.y - other.y) < 14 && distance < 20 + 7 * left.text.length;
    });
    placed.push({ ...label, ...at, text: isCovered ? "" : label.text });
  }
  return placed;
}

/** Draws labels as HTML elements. Outside React, because they move in every frame. */
export class LabelLayer {
  private readonly shown = new Map<string, HTMLElement>();
  private readonly parent: HTMLElement;

  constructor(parent: HTMLElement) {
    this.parent = parent;
  }

  draw(labels: Label[], camera: PerspectiveCamera): void {
    const { clientWidth, clientHeight } = this.parent;
    const used = new Set<string>();
    for (const label of layOut(labels, camera, clientWidth, clientHeight)) {
      used.add(label.key);
      let element = this.shown.get(label.key);
      if (!element) {
        element = document.createElement("div");
        this.parent.append(element);
        this.shown.set(label.key, element);
      }
      element.className = `label label-${label.kind} of-${label.owner ?? "none"}`;
      if (label.isDone) element.classList.add("label-done");
      if (element.textContent !== label.text) element.textContent = label.text;
      element.style.transform = `translate(${label.x.toFixed(1)}px, ${label.y.toFixed(1)}px)`;
    }
    for (const [key, element] of this.shown) {
      if (used.has(key)) continue;
      element.remove();
      this.shown.delete(key);
    }
  }

  clear(): void {
    for (const element of this.shown.values()) element.remove();
    this.shown.clear();
  }
}

// What the map shows, as plain data. The map itself (scene.ts) only draws these lists, so tests can
// check them without a real map.
import type { Feature, FeatureCollection, Geometry } from "geojson";
import sensors from "../../../config/sensors.v1.json";
import { setAt } from "../store/paths";
import type { AircraftId, Contact, Scenario } from "../types";
import { areaOutline, corners, fromLocal, sector, toLocal, type LngLat, type Point } from "./geo";

export interface JetView extends Point {
  id: AircraftId;
  heading_deg: number;
  /** Index of the next waypoint. */
  waypoint: number;
  /** What this jet's own sensors believe about the other one. */
  contacts: Contact[];
}

export interface MapView {
  scenario: Scenario;
  jets: JetView[];
  trails: Record<AircraftId, LngLat[][]>;
  /** True during a run: nothing can be moved. */
  locked: boolean;
}

export type MarkerKind = "jet" | "contact" | "waypoint" | "carrier" | "corner" | "radius";

export interface MarkerView extends Point {
  key: string;
  kind: MarkerKind;
  /** Whose colour it has. For a contact, this is the jet that sees it. */
  owner: AircraftId | null;
  label: string;
  title: string;
  heading_deg?: number;
  isDone?: boolean;
  isNext?: boolean;
  /** Which part of the scenario moves with it. Without a path it cannot be dragged. */
  path?: string;
}

/** Before a run, the jets stand at their start positions. */
export function jetsAtStart(scenario: Scenario): JetView[] {
  return scenario.aircraft.map((jet) => ({
    id: jet.id,
    lat: jet.start.lat,
    lon: jet.start.lon,
    heading_deg: jet.start.heading_deg,
    waypoint: 0,
    contacts: [],
  }));
}

const ownerOf = (name: string): AircraftId | null => (name === "A" || name === "B" ? name : null);

export function markers(view: MapView): MarkerView[] {
  const { scenario, jets, locked } = view;
  const list: MarkerView[] = [];
  const add = (marker: MarkerView) => {
    const { path: _path, ...fixed } = marker;
    list.push(locked ? fixed : marker);
  };

  if (!locked) {
    corners(scenario.map).forEach((corner, i) =>
      add({
        ...corner,
        key: `corner-${i}`,
        kind: "corner",
        owner: null,
        label: "",
        title: "Drag to resize the battle area",
        path: "map",
      }),
    );
  }

  scenario.carriers.forEach((carrier, i) => {
    const place = { lat: carrier.lat, lon: carrier.lon };
    const owner = ownerOf(carrier.supports);
    if (!locked && carrier.radar_km !== null) {
      add({
        ...fromLocal(place, carrier.radar_km * 1000, 0),
        key: `radius-${i}`,
        kind: "radius",
        owner,
        label: "",
        title: "Drag to change the carrier's radar radius",
        path: `carriers[${i}].radar_km`,
      });
    }
    add({
      ...place,
      key: `carrier-${i}`,
      kind: "carrier",
      owner,
      label: carrier.id,
      title: `${carrier.label}, supports jet ${carrier.supports}`,
      path: `carriers[${i}]`,
    });
  });

  for (const [name, course] of Object.entries(scenario.task.courses)) {
    const next = jets.find((jet) => jet.id === name)?.waypoint ?? 0;
    course.forEach((waypoint, i) =>
      add({
        lat: waypoint.lat,
        lon: waypoint.lon,
        key: `waypoint-${name}-${i}`,
        kind: "waypoint",
        owner: ownerOf(name),
        label: String(i + 1),
        title: `Jet ${name}, waypoint ${i + 1}, ${waypoint.alt_m} m`,
        isDone: locked && i < next,
        isNext: locked && i === next,
        path: `task.courses.${name}[${i}]`,
      }),
    );
  }

  jets.forEach((jet) => {
    const index = scenario.aircraft.findIndex((aircraft) => aircraft.id === jet.id);
    add({
      lat: jet.lat,
      lon: jet.lon,
      key: `jet-${jet.id}`,
      kind: "jet",
      owner: jet.id,
      label: jet.id,
      title: `Jet ${jet.id}, true position`,
      heading_deg: jet.heading_deg,
      path: `aircraft[${index}].start`,
    });
    // A contact stands where the sensor says it is, not where the other jet really is.
    for (const contact of jet.contacts) {
      add({
        lat: contact.lat,
        lon: contact.lon,
        key: `contact-${jet.id}-${contact.id}`,
        kind: "contact",
        owner: jet.id,
        label: contact.source === "own" ? "radar" : "ship",
        title: `What jet ${jet.id} sees: ${contact.source} radar, ${contact.age_s.toFixed(1)} s old`,
      });
    }
  });
  return list;
}

const round = (value: number, digits: number) => Number(value.toFixed(digits));

/** The scenario after a marker was dragged to a new place. */
export function moveMarker(
  scenario: Scenario,
  marker: Pick<MarkerView, "kind" | "path">,
  to: Point,
): Scenario {
  const { kind, path } = marker;
  if (path === undefined) return scenario;
  if (kind === "corner") {
    // The centre stays, so the opposite corner moves as well.
    const { east, north } = toLocal(scenario.map.center, to);
    const width_km = Math.max(10, Math.round(Math.abs(east) / 500));
    const height_km = Math.max(10, Math.round(Math.abs(north) / 500));
    return setAt(scenario, path, { ...scenario.map, width_km, height_km });
  }
  if (kind === "radius") {
    const carrier = scenario.carriers[Number(/\[(\d+)\]/.exec(path)?.[1])];
    if (!carrier) return scenario;
    const { east, north } = toLocal(carrier, to);
    return setAt(scenario, path, Math.max(1, Math.round(Math.hypot(east, north) / 1000)));
  }
  const moved = setAt(scenario, `${path}.lat`, round(to.lat, 4)); // 0.0001 degrees is 11 m
  return setAt(moved, `${path}.lon`, round(to.lon, 4));
}

export type ShapeKind =
  | "area"
  | "radar"
  | "coverage"
  | "datalink"
  | "course"
  | "trail"
  | "uncertainty";

function shape(kind: ShapeKind, owner: string | null, geometry: Geometry, jammed = false): Feature {
  return { type: "Feature", properties: { kind, owner, jammed }, geometry };
}

/** Everything that is an area or a line. */
export function shapes(view: MapView): FeatureCollection {
  const { scenario, jets, trails } = view;
  const list: Feature[] = [];
  const area = (kind: ShapeKind, owner: string | null, outline: LngLat[], jammed = false) =>
    list.push(shape(kind, owner, { type: "Polygon", coordinates: [outline] }, jammed));

  area("area", null, areaOutline(scenario.map));
  for (const carrier of scenario.carriers) {
    if (carrier.datalink_km !== null) {
      area("datalink", carrier.supports, sector(carrier, carrier.datalink_km * 1000));
    }
    if (carrier.radar_km !== null) {
      area("coverage", carrier.supports, sector(carrier, carrier.radar_km * 1000));
    }
  }
  for (const jet of jets) {
    const radar = scenario.aircraft.find((aircraft) => aircraft.id === jet.id)?.radar;
    if (radar && radar.range_km > 0 && radar.fov_deg > 0) {
      const factor = radar.jammed ? sensors.jamming.range_factor : 1;
      const width = Math.min(radar.fov_deg, 360);
      const cone = sector(jet, radar.range_km * 1000 * factor, jet.heading_deg, width);
      area("radar", jet.id, cone, radar.jammed);
    }
    for (const contact of jet.contacts) {
      area("uncertainty", jet.id, sector(contact, contact.error_m));
    }
  }
  for (const [name, course] of Object.entries(scenario.task.courses)) {
    const start = scenario.aircraft.find((aircraft) => aircraft.id === name)?.start;
    const points = [...(start ? [start] : []), ...course];
    const coordinates = points.map((point): LngLat => [point.lon, point.lat]);
    if (coordinates.length > 1) list.push(shape("course", name, { type: "LineString", coordinates }));
  }
  for (const [name, coordinates] of Object.entries(trails)) {
    list.push(shape("trail", name, { type: "MultiLineString", coordinates }));
  }
  return { type: "FeatureCollection", features: list };
}

// Only for drawing: the server measures again with exact formulas. Over our map these simple ones
// differ from the server's by less than 0.2%, which is less than a pixel.
import type { Scenario } from "../types";

export type LngLat = [lng: number, lat: number];
export interface Point {
  lat: number;
  lon: number;
}

const EQUATOR_M = 6378137;
const E2 = 0.00669437999014; // how flat the Earth is
const RAD = Math.PI / 180;

/** Radius of the Earth's curve from north to south, and from east to west. */
function radii(lat: number): [number, number] {
  const w = 1 - E2 * Math.sin(lat * RAD) ** 2;
  return [(EQUATOR_M * (1 - E2)) / w ** 1.5, EQUATOR_M / Math.sqrt(w)];
}

/** Metres east and north of a centre. */
export function toLocal(center: Point, point: Point): { east: number; north: number } {
  const [northRadius] = radii((center.lat + point.lat) / 2);
  const [, eastRadius] = radii(point.lat);
  const east = (point.lon - center.lon) * RAD * eastRadius * Math.cos(point.lat * RAD);
  // The shortest way to a point due east starts slightly northwards.
  const bend = (east ** 2 * Math.tan(center.lat * RAD)) / (2 * eastRadius);
  return { east, north: (point.lat - center.lat) * RAD * northRadius + bend };
}

/** The reverse of toLocal. */
export function fromLocal(center: Point, east: number, north: number): Point {
  const [northRadius, eastRadius] = radii(center.lat);
  const bend = (east ** 2 * Math.tan(center.lat * RAD)) / (2 * eastRadius);
  const lat = center.lat + (north - bend) / northRadius / RAD;
  const [, here] = radii(lat);
  return { lat, lon: center.lon + east / (here * Math.cos(lat * RAD)) / RAD };
}

/** The outline of a circle, or of a radar cone when it is less than a full turn. */
export function sector(center: Point, radiusM: number, middleDeg = 0, widthDeg = 360): LngLat[] {
  const steps = Math.max(8, Math.ceil(widthDeg / 4));
  const line: LngLat[] = [];
  for (let i = 0; i <= steps; i++) {
    const angle = (middleDeg - widthDeg / 2 + (widthDeg * i) / steps) * RAD;
    const point = fromLocal(center, radiusM * Math.sin(angle), radiusM * Math.cos(angle));
    line.push([point.lon, point.lat]);
  }
  if (widthDeg < 360) return [[center.lon, center.lat], ...line, [center.lon, center.lat]];
  line[steps] = line[0]!; // exactly closed
  return line;
}

/** Corners of the battle area: north-west, north-east, south-east, south-west. */
export function corners(map: Scenario["map"]): [Point, Point, Point, Point] {
  const [x, y] = [map.width_km * 500, map.height_km * 500];
  const at = (east: number, north: number) => fromLocal(map.center, east, north);
  return [at(-x, y), at(x, y), at(x, -y), at(-x, -y)];
}

/** The border of the battle area. The long sides are curved a little, so it needs many points. */
export function areaOutline(map: Scenario["map"]): LngLat[] {
  const [x, y] = [map.width_km * 500, map.height_km * 500];
  const turn: [number, number][] = [
    [-x, y],
    [x, y],
    [x, -y],
    [-x, -y],
    [-x, y],
  ];
  const line: LngLat[] = [];
  for (let side = 0; side < 4; side++) {
    const [from, to] = [turn[side]!, turn[side + 1]!];
    for (let i = 0; i < 16; i++) {
      const part = i / 16;
      const east = from[0] + part * (to[0] - from[0]);
      const north = from[1] + part * (to[1] - from[1]);
      const point = fromLocal(map.center, east, north);
      line.push([point.lon, point.lat]);
    }
  }
  return [...line, line[0]!];
}

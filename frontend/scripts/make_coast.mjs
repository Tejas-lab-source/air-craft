// Cuts the land around the Bay of Bengal out of Natural Earth's 1:10m map (public domain).
//
// The result, src/map2d/coast.json, is in Git, so nobody needs to run this again. To repeat it:
//   npm install --no-save world-atlas@2.0.2 topojson-client@3.1.0
//   node scripts/make_coast.mjs

import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { feature } from "topojson-client";

const [WEST, SOUTH, EAST, NORTH] = [70, 0, 106, 30];
const require = createRequire(import.meta.url);
const atlas = JSON.parse(readFileSync(require.resolve("world-atlas/land-10m.json"), "utf8"));
const land = feature(atlas, atlas.objects.land).features;

/** Cut a ring at one side of the box (Sutherland-Hodgman). */
function cut(ring, axis, limit, keepsBelow) {
  const inside = (p) => (keepsBelow ? p[axis] <= limit : p[axis] >= limit);
  const result = [];
  ring.forEach((point, i) => {
    const before = ring[(i + ring.length - 1) % ring.length];
    if (inside(point) !== inside(before)) {
      const part = (limit - before[axis]) / (point[axis] - before[axis]);
      const crossing = before.map((v, k) => v + part * (point[k] - v));
      crossing[axis] = limit;
      result.push(crossing);
    }
    if (inside(point)) result.push(point);
  });
  return result;
}

function clip(ring) {
  let open = ring.slice(0, -1);
  open = cut(open, 0, WEST, false);
  open = cut(open, 0, EAST, true);
  open = cut(open, 1, SOUTH, false);
  open = cut(open, 1, NORTH, true);
  return open.map((p) => p.map((v) => Math.round(v * 1000) / 1000)); // about 100 m
}

const onSameEdge = (a, b) =>
  (a[0] === b[0] && (a[0] === WEST || a[0] === EAST)) ||
  (a[1] === b[1] && (a[1] === SOUTH || a[1] === NORTH));

const polygons = [];
const coast = [];
for (const { geometry } of land) {
  const parts = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  for (const part of parts) {
    const rings = part.map(clip).filter((ring) => ring.length > 2);
    if (rings.length === 0) continue;
    polygons.push(rings.map((ring) => [...ring, ring[0]]));
    // The edge of the box is not a coast, so the line leaves it out.
    for (const ring of rings) {
      let line = [ring[0]];
      for (const point of [...ring.slice(1), ring[0]]) {
        if (onSameEdge(line.at(-1), point)) {
          if (line.length > 1) coast.push(line);
          line = [];
        }
        line.push(point);
      }
      if (line.length > 1) coast.push(line);
    }
  }
}

const result = {
  type: "FeatureCollection",
  features: [
    {
      type: "Feature",
      properties: { kind: "land" },
      geometry: { type: "MultiPolygon", coordinates: polygons },
    },
    {
      type: "Feature",
      properties: { kind: "coast" },
      geometry: { type: "MultiLineString", coordinates: coast },
    },
  ],
};
const file = new URL("../src/map2d/coast.json", import.meta.url);
writeFileSync(file, `${JSON.stringify(result)}\n`);
console.log(`${polygons.length} pieces of land, ${coast.length} coast lines`);

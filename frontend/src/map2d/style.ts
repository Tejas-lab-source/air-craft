// The look of the map. There are no addresses in it: everything is in this repository, so the map
// works without internet and without a key. Text is drawn by HTML markers, not by the map.
import type { StyleSpecification } from "maplibre-gl";
import type { FeatureCollection } from "geojson";
import coast from "./coast.json";

/** The same colours as in styles.css. */
export const COLORS = {
  A: "#5ba8f5",
  B: "#f0964b",
  sea: "#0c1622",
  land: "#1d2a35",
  coast: "#4a6172",
  grid: "#1a2938",
  area: "#93a7ba",
};

const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

/** One line for every degree. */
function graticule(): FeatureCollection {
  const lines: [number, number][][] = [];
  for (let lon = 60; lon <= 115; lon++) lines.push([[lon, -10], [lon, 40]]);
  for (let lat = -10; lat <= 40; lat++) lines.push([[60, lat], [115, lat]]);
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: {},
        geometry: { type: "MultiLineString", coordinates: lines },
      },
    ],
  };
}

const owner = ["match", ["get", "owner"], "A", COLORS.A, "B", COLORS.B, COLORS.area] as const;
const is = (...kinds: string[]) => ["in", ["get", "kind"], ["literal", kinds]];

export const STYLE = {
  version: 8,
  sources: {
    coast: { type: "geojson", data: coast, attribution: "Coastline: Natural Earth" },
    grid: { type: "geojson", data: graticule() },
    shapes: { type: "geojson", data: EMPTY },
  },
  layers: [
    { id: "sea", type: "background", paint: { "background-color": COLORS.sea } },
    { id: "grid", type: "line", source: "grid", paint: { "line-color": COLORS.grid } },
    {
      id: "land",
      type: "fill",
      source: "coast",
      filter: is("land"),
      paint: { "fill-color": COLORS.land },
    },
    {
      id: "coast",
      type: "line",
      source: "coast",
      filter: is("coast"),
      paint: { "line-color": COLORS.coast, "line-width": 1.2 },
    },
    {
      id: "area-fill",
      type: "fill",
      source: "shapes",
      filter: is("area"),
      paint: { "fill-color": COLORS.area, "fill-opacity": 0.05 },
    },
    {
      id: "area",
      type: "line",
      source: "shapes",
      filter: is("area"),
      paint: { "line-color": COLORS.area, "line-width": 1.5, "line-opacity": 0.8 },
    },
    {
      id: "coverage-fill",
      type: "fill",
      source: "shapes",
      filter: is("coverage"),
      paint: { "fill-color": owner, "fill-opacity": 0.05 },
    },
    {
      id: "coverage",
      type: "line",
      source: "shapes",
      filter: is("coverage"),
      paint: { "line-color": owner, "line-opacity": 0.7, "line-width": 1.2 },
    },
    {
      id: "datalink",
      type: "line",
      source: "shapes",
      filter: is("datalink"),
      paint: { "line-color": owner, "line-opacity": 0.5, "line-dasharray": [2, 4] },
    },
    {
      id: "radar-fill",
      type: "fill",
      source: "shapes",
      filter: is("radar"),
      paint: { "fill-color": owner, "fill-opacity": ["case", ["get", "jammed"], 0.05, 0.12] },
    },
    {
      id: "radar",
      type: "line",
      source: "shapes",
      filter: is("radar"),
      paint: { "line-color": owner, "line-opacity": 0.45 },
    },
    {
      id: "course",
      type: "line",
      source: "shapes",
      filter: is("course"),
      paint: { "line-color": owner, "line-opacity": 0.55, "line-dasharray": [3, 3] },
    },
    {
      id: "trail",
      type: "line",
      source: "shapes",
      filter: is("trail"),
      paint: { "line-color": owner, "line-width": 2.5 },
    },
    {
      id: "uncertainty",
      type: "line",
      source: "shapes",
      filter: is("uncertainty"),
      paint: { "line-color": owner },
    },
  ],
} as unknown as StyleSpecification;

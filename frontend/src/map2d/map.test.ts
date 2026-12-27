import { describe, expect, it } from "vitest";
import { startMoment } from "../store/clock";
import { getAt, isInside, setAt } from "../store/paths";
import { PRESET } from "../testing";
import type { Contact } from "../types";
import { markers, moveMarker, shapes, type MapView } from "./content";
import { corners, fromLocal, sector, toLocal } from "./geo";

const TRAILS = { A: [], B: [] };

function viewWithContact(locked = true): MapView {
  const contact: Contact = {
    id: "T1",
    source: "own",
    lat: 15.41,
    lon: 88.75,
    alt_m: 7000,
    age_s: 0.5,
    error_m: 100,
  };
  const jets = startMoment(PRESET).state.aircraft.map((jet) =>
    jet.id === "A" ? { ...jet, contacts: [contact] } : jet,
  );
  return { scenario: PRESET, jets, trails: TRAILS, locked };
}

describe("geography for drawing", () => {
  const center = { lat: 15, lon: 88 };

  // Expected numbers from the backend: aircraft.simulation.geo.to_local and from_local.
  it.each([
    [14.2, 86.8, -129531, -88171],
    [16.3, 89.8, 192386, 144656],
    [15, 89.86, 200042, 840],
    [13.65, 88, 0, -149367],
  ])("agrees with the server at %f, %f", (lat, lon, east, north) => {
    const local = toLocal(center, { lat, lon });
    expect(Math.abs(local.east - east)).toBeLessThan(400); // 400 m is less than one pixel
    expect(Math.abs(local.north - north)).toBeLessThan(400);
  });

  it("goes there and back", () => {
    const point = fromLocal(center, 120_000, -80_000);
    const { east, north } = toLocal(center, point);
    expect(Math.hypot(east - 120_000, north + 80_000)).toBeLessThan(400);
  });

  it("draws a radar cone that points across north", () => {
    const cone = sector(center, 100_000, 350, 60); // from 320 over north to 20 degrees
    const inside = cone.slice(1, -1);
    expect(inside.every(([, lat]) => lat > center.lat)).toBe(true);
    expect(Math.min(...inside.map(([lon]) => lon))).toBeLessThan(87.5);
    expect(Math.max(...inside.map(([lon]) => lon))).toBeGreaterThan(88.2);
  });
});

describe("paths", () => {
  it("reads and changes one value and leaves the rest", () => {
    const changed = setAt(PRESET, "aircraft[1].fuel_kg", 1234);
    expect(getAt(changed, "aircraft[1].fuel_kg")).toBe(1234);
    expect(getAt(PRESET, "aircraft[1].fuel_kg")).toBe(3000);
    expect(changed.aircraft[0]).toBe(PRESET.aircraft[0]);
  });

  it("knows which part a problem belongs to", () => {
    expect(isInside("aircraft[1].start.lat", "aircraft[1]")).toBe(true);
    expect(isInside("aircraft[1].start.lat", "aircraft[1].start.la")).toBe(false);
  });
});

describe("contacts and true jets", () => {
  it("are separate markers at separate places", () => {
    const list = markers(viewWithContact());
    const trueB = list.find((marker) => marker.key === "jet-B")!;
    const seen = list.filter((marker) => marker.kind === "contact");
    expect(seen).toHaveLength(1);
    expect(seen[0]).toMatchObject({ lat: 15.41, lon: 88.75, owner: "A" }); // the colour of A
    expect(trueB).toMatchObject({ kind: "jet", lat: 15.4, lon: 88.8, owner: "B" });
  });

  it("shows no contact when nothing is detected", () => {
    const view = { ...viewWithContact(), jets: startMoment(PRESET).state.aircraft };
    expect(markers(view).some((marker) => marker.kind === "contact")).toBe(false);
  });

  it("draws the uncertainty of the contact, not of the true jet", () => {
    const circle = shapes(viewWithContact()).features.find(
      (feature) => feature.properties?.kind === "uncertainty",
    )!;
    const outline = (circle.geometry as GeoJSON.Polygon).coordinates[0]!;
    expect(outline[0]![1]).toBeCloseTo(15.41, 2);
  });
});

describe("dragging", () => {
  it("is not possible during a run", () => {
    const free = markers(viewWithContact(false));
    expect(free.filter((marker) => marker.path !== undefined)).toHaveLength(4 + 2 + 10 + 2);
    expect(markers(viewWithContact(true)).every((marker) => marker.path === undefined)).toBe(true);
  });

  it("resizes the battle area around its centre", () => {
    const corner = corners({ ...PRESET.map, width_km: 500, height_km: 200 })[1];
    const moved = moveMarker(PRESET, { kind: "corner", path: "map" }, corner);
    expect(moved.map).toEqual({ ...PRESET.map, width_km: 500, height_km: 200 });
  });

  it("changes the ship's radius from any side", () => {
    const to = fromLocal(PRESET.carriers[0]!, 0, 90_000);
    const moved = moveMarker(PRESET, { kind: "radius", path: "carriers[0].radar_km" }, to);
    expect(moved.carriers[0]!.radar_km).toBe(90);
  });

  it("halves the drawn range of a jammed radar", () => {
    const top = (scenario: typeof PRESET) => {
      const view = { scenario, jets: startMoment(scenario).state.aircraft, trails: TRAILS, locked: false };
      const cone = shapes(view).features.find((f) => f.properties?.kind === "radar")!;
      return Math.max(...(cone.geometry as GeoJSON.Polygon).coordinates[0]!.map((p) => p[0]!));
    };
    const start = PRESET.aircraft[0]!.start.lon;
    const jammed = setAt(PRESET, "aircraft[0].radar.jammed", true);
    expect((top(jammed) - start) / (top(PRESET) - start)).toBeCloseTo(0.5, 2);
  });
});

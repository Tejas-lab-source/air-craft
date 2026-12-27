import { BufferGeometry, Material, Mesh, PerspectiveCamera, Quaternion, Texture, Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { fromLocal, toLocal } from "../map2d/geo";
import { blendAngles, toAngles, toQuaternion } from "../store/orientation";
import { PRESET, snapshot } from "../testing";
import { FIXED_CAMERAS, FlyBy, type CameraInput } from "./cameras";
import { buildJet } from "./jet";
import { layOut, project, type Label } from "./labels";
import type { Model } from "./model";
import { attitude, place } from "./place";
import { buildCoast, buildSea, buildShip, buildSky, buildWaypoint } from "./world";

const NOSE = new Vector3(0, 0, -1);
const RIGHT_WING = new Vector3(1, 0, 0);
const level = (heading_deg: number) => ({ heading_deg, pitch_deg: 0, roll_deg: 0 });
const point = (direction: Vector3, rotation: Quaternion) => direction.clone().applyQuaternion(rotation);

describe("attitude", () => {
  it.each([
    [0, [0, 0, -1]],
    [90, [1, 0, 0]],
    [180, [0, 0, 1]],
    [270, [-1, 0, 0]],
  ])("points the nose to heading %d", (heading, [x, y, z]) => {
    const nose = point(NOSE, toQuaternion(level(heading)));
    expect(nose.distanceTo(new Vector3(x, y, z))).toBeLessThan(1e-9);
  });

  it("puts the right wing down in a right bank, and the nose up in a climb", () => {
    expect(point(RIGHT_WING, toQuaternion({ ...level(70), roll_deg: 40 })).y).toBeLessThan(-0.6);
    expect(point(NOSE, toQuaternion({ ...level(70), pitch_deg: 20 })).y).toBeCloseTo(0.342, 3);
  });

  it.each([
    [359, 1, 0.5, 0],
    [1, 359, 0.5, 0],
    [350, 20, 0.5, 5],
    [10, 350, 0.25, 5],
  ])("blends from heading %d to %d the short way", (from, to, part, expected) => {
    const { heading_deg } = blendAngles(level(from), level(to), part);
    expect(((heading_deg - expected + 540) % 360) - 180).toBeCloseTo(0, 6);
  });

  it("turns smoothly through a full roll", () => {
    let last = toQuaternion(level(30));
    for (let roll = 0; roll < 360; roll += 5) {
      const at = (deg: number) => ({ ...level(30), roll_deg: ((deg + 180) % 360) - 180 });
      for (const part of [0.25, 0.5, 0.75, 1]) {
        const angles = blendAngles(at(roll), at(roll + 5), part);
        const now = toQuaternion(angles);
        expect(last.angleTo(now)).toBeLessThan((1.26 * Math.PI) / 180); // never a leap
        expect(point(NOSE, now).angleTo(point(NOSE, toQuaternion(level(30))))).toBeLessThan(1e-4);
        last = now;
      }
    }
  });

  it("gives back the angles that it was made from", () => {
    const angles = { heading_deg: 222, pitch_deg: -35, roll_deg: 151 };
    const back = toAngles(toQuaternion(angles));
    expect(back.heading_deg).toBeCloseTo(222, 6);
    expect(back.pitch_deg).toBeCloseTo(-35, 6);
    expect(back.roll_deg).toBeCloseTo(151, 6);
  });
});

describe("the map and the 3D view", () => {
  const { center } = PRESET.map;

  it("agree on the position of both jets", () => {
    for (const jet of snapshot(0).aircraft) {
      const inWorld = place(center, jet, jet.alt_m);
      const { east, north } = toLocal(center, jet); // what the map measures with
      expect([inWorld.x, inWorld.y, -inWorld.z]).toEqual([east, jet.alt_m, north]);
      const back = fromLocal(center, inWorld.x, -inWorld.z);
      expect(back.lat).toBeCloseTo(jet.lat, 2);
      expect(back.lon).toBeCloseTo(jet.lon, 2);
    }
  });

  it("point the nose along the way that the jet flies, also far from the centre", () => {
    for (const heading_deg of [0, 45, 135, 200, 300]) {
      const start = { lat: 16.2, lon: 89.8 };
      // A short flight on this heading, on the real Earth.
      const next = fromLocal(
        start,
        500 * Math.sin((heading_deg * Math.PI) / 180),
        500 * Math.cos((heading_deg * Math.PI) / 180),
      );
      const way = place(center, next, 7000).sub(place(center, start, 7000)).normalize();
      const nose = point(NOSE, attitude(center, { ...start, ...level(heading_deg) }));
      expect((nose.angleTo(way) * 180) / Math.PI).toBeLessThan(0.2);
    }
  });
});

describe("the jet", () => {
  const show = (surfaces: object, changes = {}) => {
    const jet = buildJet("A", "low");
    const neutral = { aileron_deg: 0, elevator_deg: 0, rudder_deg: 0 };
    const state = snapshot(0, { surfaces: { ...neutral, ...surfaces }, ...changes }).aircraft[0]!;
    jet.show(state, 0);
    return jet.parts;
  };
  /** Where the rear edge of a surface goes. */
  const rear = (part: { quaternion: Quaternion }) => point(new Vector3(0, 0, 1), part.quaternion);

  it("moves the surfaces the way that turns the jet", () => {
    const rolling = show({ aileron_deg: 15 }); // to the right
    expect(rear(rolling.leftAileron).y).toBeLessThan(-0.2);
    expect(rear(rolling.rightAileron).y).toBeGreaterThan(0.2);
    expect(rear(show({ elevator_deg: 10 }).stabilizers).y).toBeGreaterThan(0.1); // nose up
    expect(rear(show({ rudder_deg: 10 }).rudder).x).toBeGreaterThan(0.1); // nose right
  });

  it("shows a flame only with afterburner, and a longer one with more power", () => {
    expect(show({}, { throttle: 0.5, afterburner: false }).flame.visible).toBe(false);
    const small = show({}, { throttle: 0.6, afterburner: true }).flame;
    const large = show({}, { throttle: 1, afterburner: true }).flame;
    expect(small.visible).toBe(true);
    expect(large.scale.z).toBeGreaterThan(small.scale.z);
  });

  it("stays level when an old recording has no surfaces", () => {
    expect(rear(show({}, { surfaces: null }).leftAileron).y).toBeCloseTo(0);
  });
});

describe("cameras", () => {
  const input = (roll_deg = 0): CameraInput => ({
    jet: toQuaternion({ ...level(90), roll_deg }),
    at: new Vector3(1000, 7000, 0),
    speed_mps: 250,
    waypoint: new Vector3(40_000, 7000, 0),
    playSpeed: 1,
  });

  it("look at the jet", () => {
    for (const camera of [FIXED_CAMERAS.side, FIXED_CAMERAS.tower]) {
      const { position, rotation } = camera(input());
      expect(point(NOSE, rotation).angleTo(position.clone().negate())).toBeLessThan(1e-6);
    }
  });

  it("chase from behind without banking, while the cockpit banks with the jet", () => {
    const { position, rotation } = FIXED_CAMERAS.chase(input(50));
    expect(position.x).toBeLessThan(-20); // the jet flies east
    expect(point(RIGHT_WING, rotation).y).toBeCloseTo(0, 9);
    expect(point(RIGHT_WING, FIXED_CAMERAS.cockpit(input(50)).rotation).y).toBeLessThan(-0.7);
  });

  it("fly-by stands still until the jet has passed", () => {
    const flyBy = new FlyBy();
    const places = [0, 200, 400, 600, 1200].map((flown) => {
      const at = new Vector3(1000 + flown, 7000, 0);
      return flyBy.pose({ ...input(), at }).position.add(at).x;
    });
    expect(places[1]).toBe(places[0]);
    expect(places[3]).toBe(places[0]);
    expect(places[4]).toBeGreaterThan(places[0]! + 500);
  });
});

it("marks a jet that is too far away to be seen, and never one that is near", () => {
  const camera = new PerspectiveCamera(50, 1.5, 0.3, 1e6);
  camera.updateMatrixWorld();
  const jetAt = (z: number) =>
    project({ kind: "jet", position: new Vector3(0, 0, z), size_m: 15 }, camera, 900, 600);
  expect(jetAt(-100_000)).toEqual({ x: 450, y: 300 });
  expect(jetAt(-40)).toBeNull();
  expect(jetAt(5000)).toBeNull(); // behind the camera
});

it("does not write two labels over each other", () => {
  const camera = new PerspectiveCamera(50, 1.5, 0.3, 1e6);
  camera.updateMatrixWorld();
  const label = (text: string, x: number): Label => ({
    key: text, kind: "waypoint", owner: "A", size_m: 0, text, position: new Vector3(x, 0, -10_000),
  });
  const placed = layOut([label("1  44 km", 0), label("3", 100), label("4", 4000)], camera, 900, 600);
  expect(placed.map(({ text }) => text)).toEqual(["1  44 km", "", "4"]);
});

describe("memory", () => {
  /** Everything in a model that lives on the graphics card. */
  function parts(model: Model): Set<BufferGeometry | Material | Texture> {
    const found = new Set<BufferGeometry | Material | Texture>();
    model.object.traverse((part) => {
      if (!("geometry" in part)) return;
      const { geometry, material } = part as Mesh;
      found.add(geometry);
      for (const entry of [material].flat()) {
        found.add(entry);
        const uniforms = "uniforms" in entry ? Object.values(entry.uniforms as object) : [];
        for (const { value } of uniforms) if (value instanceof Texture) found.add(value);
      }
    });
    return found;
  }

  it.each([
    ["jet", () => buildJet("A", "high")],
    ["sea", () => buildSea("high")],
    ["sky", () => buildSky()],
    ["ship", () => buildShip("#fff")],
    ["waypoint", () => buildWaypoint("#fff", 7000, 1000)],
    ["coast", () => buildCoast({ lat: 14, lon: 81 })],
  ])("is given back completely by the %s", (_, build: () => Model) => {
    const model = build();
    const all = parts(model);
    expect(all.size).toBeGreaterThan(1);
    const freed = new Set<unknown>();
    for (const part of all) {
      (part as BufferGeometry).addEventListener("dispose", () => freed.add(part));
    }
    model.dispose();
    expect(freed.size).toBe(all.size);
  });

  it("draws the coast near India", () => {
    expect(buildCoast({ lat: 14, lon: 81 }).object.children.length).toBeGreaterThan(0);
  });
});

// A generic jet of our own design: no real aircraft, no markings. It is 15 m long, its nose points
// to -z and its right wing to +x. The surfaces and the flame only show what the server sends.
import {
  AdditiveBlending,
  BoxGeometry,
  CircleGeometry,
  CylinderGeometry,
  DoubleSide,
  ExtrudeGeometry,
  Group,
  LatheGeometry,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  Shape,
  SphereGeometry,
  Vector2,
  Vector3,
  type Material,
} from "three";
import type { AircraftId, AircraftSnapshot } from "../types";
import type { Quality } from "../store/view";
import { disposeAll, type Model } from "./model";

export const JET_LENGTH_M = 15;
const COLORS: Record<AircraftId, string> = { A: "#5ba8f5", B: "#f0964b" };
const RUDDER_HINGE = new Vector3(0, 2.8, 0.4).normalize();

type Corner = [x: number, z: number];

/** A flat plate from its outline, seen from above. */
function plate(outline: Corner[], thickness: number, material: Material): Mesh {
  const shape = new Shape(outline.map(([x, z]) => new Vector2(x, -z)));
  const geometry = new ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false });
  geometry.translate(0, 0, -thickness / 2).rotateX(-Math.PI / 2);
  return new Mesh(geometry, material);
}

/** Two plates: right as given, left mirrored. */
function both(outline: Corner[], thickness: number, material: Material): [right: Mesh, left: Mesh] {
  const left = outline.map(([x, z]): Corner => [-x, z]).reverse();
  return [plate(outline, thickness, material), plate(left, thickness, material)];
}

export interface JetModel extends Model {
  /** Show the surfaces and the flame of a snapshot. */
  show(jet: AircraftSnapshot, sim_time_s: number): void;
  parts: Record<"leftAileron" | "rightAileron" | "stabilizers" | "rudder" | "flame", Group>;
}

export function buildJet(id: AircraftId, quality: Quality): JetModel {
  const round = quality === "high" ? 40 : 14;
  const skin = new MeshStandardMaterial({ color: "#98a3ad", roughness: 0.55, metalness: 0.25 });
  const edge = new MeshStandardMaterial({ color: "#7d8893", roughness: 0.6, metalness: 0.25 });
  const dark = new MeshStandardMaterial({ color: "#23282d", roughness: 0.7, side: DoubleSide });
  const glass = new MeshStandardMaterial({ color: "#1b2731", roughness: 0.12, metalness: 0.7 });
  const accent = new MeshStandardMaterial({ color: COLORS[id], roughness: 0.5 });

  const object = new Group();
  const group = (x: number, y: number, z: number, ...children: Mesh[]) => {
    const part = new Group();
    part.position.set(x, y, z);
    // The children were drawn in the jet's own metres, so they move back by the same way.
    for (const child of children) {
      child.position.set(-x, -y, -z);
      part.add(child);
    }
    object.add(part);
    return part;
  };

  // Body: a round shape, [radius, place from the nose].
  const body = new LatheGeometry(
    [
      [0, 0], [0.07, 0.25], [0.2, 1], [0.35, 2.1], [0.52, 3.6], [0.72, 5.6],
      [0.84, 8], [0.82, 10.4], [0.72, 12.6], [0.62, 13.6],
    ].map(([radius, place]) => new Vector2(radius, place)),
    round,
  );
  body.rotateX(Math.PI / 2).translate(0, 0, -7.5);
  const nozzle = new CylinderGeometry(0.62, 0.48, 1.1, round, 1, true);
  nozzle.rotateX(-Math.PI / 2).translate(0, 0, 6.55);
  const engine = new CircleGeometry(0.6, round).translate(0, 0, 6.15);
  const canopy = new SphereGeometry(1, round, round / 2);
  canopy.scale(0.42, 0.74, 1.75).translate(0, 0.45, -3.2);
  // The air intake under the body: an oval tube that melts into it at the back.
  const intake = new CylinderGeometry(0.5, 0.62, 4.6, round, 1, true);
  intake.rotateX(-Math.PI / 2).scale(1.05, 0.72, 1).translate(0, -0.52, -0.5);
  const mouth = new CircleGeometry(0.49, round).rotateY(Math.PI);
  mouth.scale(1.05, 0.72, 1).translate(0, -0.52, -2.6);
  const spine = new BoxGeometry(0.42, 0.42, 5.4).translate(0, 0.78, 0.6);
  object.add(
    new Mesh(body, skin),
    new Mesh(nozzle, dark),
    new Mesh(engine, dark),
    new Mesh(canopy, glass),
    new Mesh(intake, skin),
    new Mesh(mouth, dark),
    new Mesh(spine, skin),
  );

  // Wings, with the ailerons as separate plates behind them.
  object.add(...both([[0.5, -3.6], [0.95, -1.5], [0.95, 0.2], [0.5, 0.2]], 0.1, skin));
  object.add(
    ...both([[0.6, -1.6], [4.6, 1.7], [4.6, 2.9], [4.1, 2.9], [4.1, 2.3], [1.2, 2.3], [1.2, 2.9],
      [0.6, 2.9]], 0.14, skin),
  );
  object.add(...both([[4.6, 1.3], [4.75, 1.3], [4.75, 3.2], [4.6, 3.2]], 0.16, accent));
  const [right, left] = both([[1.23, 2.33], [4.07, 2.33], [4.07, 3.05], [1.23, 3.05]], 0.1, edge);
  const rightAileron = group(2.6, 0, 2.33, right);
  const leftAileron = group(-2.6, 0, 2.33, left);

  // The whole tail plane turns, as on many fast jets.
  const stabilizers = group(
    0, 0, 5.6,
    ...both([[0.62, 4.4], [2.7, 5.8], [2.7, 6.7], [0.62, 6.5]], 0.1, edge),
  );

  // Fin and rudder. They are drawn lying down and then stood up: x becomes height.
  const stand = (mesh: Mesh) => {
    mesh.geometry.rotateZ(Math.PI / 2);
    return mesh;
  };
  object.add(stand(plate([[0.6, 2.6], [3.5, 5.3], [3.5, 6], [0.6, 5.55]], 0.14, skin)));
  object.add(stand(plate([[3.5, 5.25], [3.68, 5.4], [3.68, 6.75], [3.5, 6.75]], 0.16, accent)));
  const rudder = group(
    0, 0.7, 5.6,
    stand(plate([[0.75, 5.6], [3.45, 6.03], [3.45, 6.75], [0.75, 6.35]], 0.09, edge)),
  );

  // Flame: two cones that shine through each other.
  const cone = (radius: number, length: number, color: string, opacity: number) => {
    const geometry = new CylinderGeometry(0.02, radius, length, 20, 1, true);
    geometry.rotateX(Math.PI / 2).translate(0, 0, length / 2);
    const material = new MeshBasicMaterial({
      color, opacity, transparent: true, blending: AdditiveBlending, side: DoubleSide,
      depthWrite: false, fog: false,
    });
    return new Mesh(geometry, material);
  };
  const flame = new Group();
  flame.position.set(0, 0, 7);
  flame.add(cone(0.46, 6, "#ff8a3c", 0.5), cone(0.3, 3.4, "#a9d4ff", 0.8));
  flame.visible = false;
  object.add(flame);

  return {
    object,
    parts: { leftAileron, rightAileron, stabilizers, rudder, flame },
    show({ surfaces, afterburner, throttle }, sim_time_s) {
      const { aileron_deg, elevator_deg, rudder_deg } =
        surfaces ?? { aileron_deg: 0, elevator_deg: 0, rudder_deg: 0 };
      // A turn around +x moves the rear edge down. A roll to the right needs the left aileron down
      // and the right one up. To raise the nose, the rear edge of the tail plane goes up.
      leftAileron.rotation.x = aileron_deg * MathUtils.DEG2RAD;
      rightAileron.rotation.x = -aileron_deg * MathUtils.DEG2RAD;
      stabilizers.rotation.x = -elevator_deg * MathUtils.DEG2RAD;
      rudder.quaternion.setFromAxisAngle(RUDDER_HINGE, rudder_deg * MathUtils.DEG2RAD);
      flame.visible = afterburner;
      // The throttle is above 0.5 with afterburner. The small flicker is only for the eye.
      const power = MathUtils.clamp((throttle - 0.5) * 2, 0, 1);
      flame.scale.set(1, 1, (0.45 + 0.55 * power) * (1 + 0.05 * Math.sin(sim_time_s * 90)));
    },
    dispose: () => disposeAll(object),
  };
}

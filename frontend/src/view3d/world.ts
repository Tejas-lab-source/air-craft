// Sea, sky, coast, ships and waypoints. The sea is flat (PROJECT.md section 19.1).
import {
  BackSide,
  BoxGeometry,
  BufferGeometry,
  CircleGeometry,
  Color,
  DataTexture,
  Float32BufferAttribute,
  Group,
  Line,
  LineBasicMaterial,
  LinearFilter,
  LinearMipmapLinearFilter,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  Path,
  RepeatWrapping,
  Shape,
  ShaderMaterial,
  ShapeGeometry,
  SphereGeometry,
  TorusGeometry,
  Vector2,
  Vector3,
} from "three";
import coast from "../map2d/coast.json";
import type { Quality } from "../store/view";
import type { Point } from "../map2d/geo";
import { disposeAll, type Model } from "./model";
import { place } from "./place";

export const HAZE = new Color("#a9bfd0");
/** After this many metres, haze hides about two thirds of an object. */
export const HAZE_M = 160_000;
export const SUN = new Vector3(-0.45, 0.62, 0.45).normalize();
const SEA_RADIUS_M = 900_000;
const WAVES_M = 8192; // the wave pattern repeats, and all its sizes fit into this
const LAND_REACH_M = 600_000;

const COMMON = /* glsl */ `
  uniform vec3 haze;
  uniform vec3 sun;
  vec3 sky(vec3 direction) {
    float up = max(direction.y, 0.0);
    vec3 color = mix(haze, vec3(0.13, 0.32, 0.62), 1.0 - exp(-up * 4.5));
    float shine = max(dot(direction, sun), 0.0);
    return color + vec3(1.0, 0.86, 0.62) * (0.22 * pow(shine, 12.0) + 2.0 * pow(shine, 2500.0));
  }
`;

/** Follows the camera and is drawn behind everything. */
export function buildSky(): Model {
  const material = new ShaderMaterial({
    uniforms: { haze: { value: HAZE }, sun: { value: SUN } },
    vertexShader: /* glsl */ `
      varying vec3 direction;
      void main() {
        direction = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 direction;
      ${COMMON}
      void main() {
        gl_FragColor = vec4(sky(normalize(direction)), 1.0);
        #include <colorspace_fragment>
      }`,
    side: BackSide,
    depthTest: false,
    depthWrite: false,
  });
  const object = new Mesh(new SphereGeometry(1000, 32, 24), material);
  object.renderOrder = -2;
  object.frustumCulled = false;
  return { object, dispose: () => disposeAll(object) };
}

/** Slopes of a calm sea: many small waves that fit together at the edges. */
function waveTexture(size: number): DataTexture {
  // A simple repeatable row of numbers, so that the sea looks the same every time.
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const waves = Array.from({ length: 36 }, () => {
    const [x, z] = [Math.round(random() * 40 - 20), Math.round(random() * 40 - 20)];
    return { x, z, phase: random() * 2 * Math.PI, height: 1 / (2 + Math.hypot(x, z)) };
  });
  const data = new Uint8Array(size * size * 4);
  for (let i = 0; i < size * size; i++) {
    const [u, v] = [((i % size) / size) * 2 * Math.PI, (Math.floor(i / size) / size) * 2 * Math.PI];
    let [slopeX, slopeZ] = [0, 0];
    for (const wave of waves) {
      const slope = wave.height * Math.cos(wave.x * u + wave.z * v + wave.phase);
      slopeX += wave.x * slope;
      slopeZ += wave.z * slope;
    }
    data.set([128 + slopeX * 12, 128 + slopeZ * 12, 0, 255], i * 4);
  }
  const texture = new DataTexture(data, size, size);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.magFilter = LinearFilter;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.needsUpdate = true;
  return texture;
}

export interface SeaModel extends Model {
  /** `camera` in metres from the centre of the battle area. The water stays where it is. */
  moveTo(camera: Vector3): void;
}

export function buildSea(quality: Quality): SeaModel {
  const waves = waveTexture(quality === "high" ? 256 : 128);
  waves.anisotropy = quality === "high" ? 8 : 1;
  const material = new ShaderMaterial({
    defines: quality === "high" ? { FINE: 1 } : {},
    uniforms: {
      haze: { value: HAZE },
      sun: { value: SUN },
      waves: { value: waves },
      shift: { value: new Vector2() },
      hazeLength: { value: HAZE_M },
    },
    vertexShader: /* glsl */ `
      varying vec3 fromCamera;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        fromCamera = world.xyz - cameraPosition;
        gl_Position = projectionMatrix * viewMatrix * world;
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 fromCamera;
      uniform sampler2D waves;
      uniform vec2 shift;
      uniform float hazeLength;
      ${COMMON}
      vec2 slope(vec2 at, float size) { return texture2D(waves, at / size).xy - 0.5; }
      void main() {
        // Small numbers near the camera, because graphics cards count with few digits.
        vec2 at = fromCamera.xz + shift;
        vec2 tilt = 0.35 * slope(at, 8192.0) + 0.45 * slope(at, 1024.0);
        #ifdef FINE
          tilt += 0.4 * slope(at, 256.0) + 0.4 * slope(at, 64.0);
        #endif
        vec3 normal = normalize(vec3(-tilt.x, 1.6, -tilt.y));
        vec3 view = normalize(fromCamera);
        vec3 mirrored = reflect(view, normal);
        mirrored.y = abs(mirrored.y);
        float mirror = 0.03 + 0.97 * pow(1.0 - max(dot(-view, normal), 0.0), 5.0);
        vec3 water = vec3(0.012, 0.07, 0.125) * (0.75 + 0.9 * dot(normal, sun));
        vec3 glint = vec3(1.0, 0.88, 0.7) * 0.5 * pow(max(dot(mirrored, sun), 0.0), 90.0);
        vec3 color = mix(water, sky(mirrored), min(mirror, 0.75)) + glint;
        float far = length(fromCamera) / hazeLength;
        color = mix(haze, color, exp(-far * far));
        gl_FragColor = vec4(color, 1.0);
        #include <colorspace_fragment>
      }`,
    depthTest: false,
    depthWrite: false,
  });
  const geometry = new CircleGeometry(SEA_RADIUS_M, 48).rotateX(-Math.PI / 2);
  const object = new Mesh(geometry, material);
  object.renderOrder = -1;
  object.frustumCulled = false;
  const shift = material.uniforms.shift!.value as Vector2;
  return {
    object,
    moveTo(camera) {
      object.position.set(camera.x, 0, camera.z);
      shift.set(camera.x % WAVES_M, camera.z % WAVES_M);
    },
    dispose: () => disposeAll(object),
  };
}

/** Land near the battle area, as flat shapes. Often there is none: the bay is large. */
export function buildCoast(center: Point): Model {
  const object = new Group();
  const material = new MeshStandardMaterial({ color: "#4d5a45", roughness: 1 });
  const land = coast.features.find((feature) => feature.properties.kind === "land")!;
  const flat = (ring: number[][]) =>
    ring.map(([lon, lat]) => {
      const { x, z } = place(center, { lat: lat!, lon: lon! }, 0);
      return new Vector2(x, -z);
    });
  for (const [outline, ...lakes] of land.geometry.coordinates as number[][][][]) {
    const ring = cutToReach(flat(outline!));
    if (ring.length < 3) continue;
    const shape = new Shape(ring);
    for (const lake of lakes) {
      const hole = cutToReach(flat(lake));
      if (hole.length > 2) shape.holes.push(new Path(hole));
    }
    const mesh = new Mesh(new ShapeGeometry(shape).rotateX(-Math.PI / 2), material);
    mesh.position.y = 5;
    object.add(mesh);
  }
  return {
    object,
    dispose() {
      disposeAll(object);
      material.dispose();
    },
  };
}

/** The part of an outline within reach, cut side by side. */
function cutToReach(ring: Vector2[]): Vector2[] {
  let result = ring;
  for (const axis of ["x", "y"] as const) {
    for (const side of [1, -1]) {
      const isInside = (point: Vector2) => point[axis] * side <= LAND_REACH_M;
      result = result.flatMap((point, i) => {
        const before = result.at(i - 1)!;
        const cut: Vector2[] = [];
        if (isInside(point) !== isInside(before)) {
          const part = (LAND_REACH_M * side - before[axis]) / (point[axis] - before[axis]);
          cut.push(before.clone().lerp(point, part));
        }
        return isInside(point) ? [...cut, point] : cut;
      });
    }
  }
  return result;
}

/** A simple support ship, 180 m long, with a radar mast. Not a real one. */
export function buildShip(color: string): Model {
  const object = new Group();
  const grey = new MeshStandardMaterial({ color: "#6f7b85", roughness: 0.8 });
  const paint = new MeshStandardMaterial({ color, roughness: 0.6 });
  const hull = new Shape([
    new Vector2(-14, -90), new Vector2(14, -90), new Vector2(15, 40), new Vector2(0, 90),
    new Vector2(-15, 40),
  ]);
  const deck = new ShapeGeometry(hull).rotateX(-Math.PI / 2).translate(0, 14, 0);
  const box = (x: number, y: number, z: number, height: number, at: number) =>
    new BoxGeometry(x, y, z).translate(0, height, at);
  object.add(
    new Mesh(deck, grey),
    new Mesh(box(28, 14, 130, 7, 25), grey),
    new Mesh(box(20, 18, 34, 23, 20), grey),
    new Mesh(box(3, 30, 3, 47, 20), grey),
    new Mesh(box(22, 5, 2, 62, 20), paint),
  );
  return { object, dispose: () => disposeAll(object) };
}

/** A thin line from the sea to the waypoint, and a ring as wide as the waypoint counts. */
export function buildWaypoint(color: string, alt_m: number, radius_m: number): Model {
  const object = new Group();
  const pole = new BufferGeometry();
  pole.setAttribute("position", new Float32BufferAttribute([0, -alt_m, 0, 0, 0, 0], 3));
  const thin = new LineBasicMaterial({ color, transparent: true, opacity: 0.55 });
  const ring = new TorusGeometry(radius_m, 2.5, 6, 72).rotateX(Math.PI / 2);
  const bright = new MeshBasicMaterial({ color, transparent: true, opacity: 0.8 });
  object.add(new Line(pole, thin), new Mesh(ring, bright));
  return { object, dispose: () => disposeAll(object) };
}

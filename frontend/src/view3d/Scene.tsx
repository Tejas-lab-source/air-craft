// The 3D world. React builds it once; in every frame the objects are moved directly through refs.
import { useFrame, useThree } from "@react-three/fiber";
import { useCallback, useEffect, useMemo, useRef, type RefObject } from "react";
import { Quaternion, Vector3, type Group, type PerspectiveCamera } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Clock, Moment } from "../store/moment";
import { useView, type CameraKind } from "../store/view";
import { AIRCRAFT_IDS, type AircraftId, type AircraftSnapshot, type Scenario } from "../types";
import { FIXED_CAMERAS, FlyBy, type CameraInput } from "./cameras";
import { buildJet, JET_LENGTH_M, type JetModel } from "./jet";
import { distanceText, LabelLayer, type Label } from "./labels";
import { useModel } from "./model";
import { attitude, place } from "./place";
import { buildCoast, buildSea, buildShip, buildSky, buildWaypoint, HAZE, HAZE_M, SUN } from "./world";

const COLORS: Record<string, string> = { A: "#5ba8f5", B: "#f0964b" };
const PLAIN = "#93a7ba";

export interface SceneProps {
  scenario: Scenario;
  /** Tells what to show. The scene never asks another store. */
  clock: Clock;
  camera: CameraKind;
  follow: AircraftId;
  /** Mark what the followed jet's sensors report. For a player, who does not get the other jet. */
  showContacts?: boolean;
}

export function Scene(props: SceneProps & { labels: RefObject<HTMLDivElement | null> }) {
  const { scenario, clock, camera: kind, follow, showContacts = false, labels } = props;
  const quality = useView((state) => state.quality);
  const advance = useThree((state) => state.advance);
  const world = useRef<Group>(null);
  const moment = useRef<Moment | null>(null);

  const sky = useModel(useCallback(() => buildSky(), []));
  const sea = useModel(useCallback(() => buildSea(quality), [quality]));
  const jetA = useModel(useCallback(() => buildJet("A", quality), [quality]));
  const jetB = useModel(useCallback(() => buildJet("B", quality), [quality]));
  const models: Record<AircraftId, JetModel> = useMemo(() => ({ A: jetA, B: jetB }), [jetA, jetB]);
  const eye = useEye(kind, follow);
  const layer = useLabels(labels);

  // The shared clock decides when a picture is drawn, so this view shows the same moment as the map.
  useEffect(
    () =>
      clock.onFrame((now, time) => {
        moment.current = now;
        advance(time);
      }),
    [advance, clock],
  );

  useFrame(({ camera }) => {
    const now = moment.current;
    if (now === null || world.current === null) return;
    const { center } = now.scenario.map;
    const jets = now.state.aircraft;
    const followed = jets.find((jet) => jet.id === follow) ?? jets[0];
    if (!followed) return;

    // The followed jet stays at 0, 0, 0 and the world moves. Graphics cards count with few digits:
    // far from 0, everything would shake.
    const at = place(center, followed, followed.alt_m);
    world.current.position.copy(at).negate();
    for (const id of AIRCRAFT_IDS) {
      const jet = jets.find((entry) => entry.id === id);
      const { object, show } = models[id];
      object.visible = jet !== undefined;
      if (!jet) continue;
      place(center, jet, jet.alt_m, object.position);
      attitude(center, jet, object.quaternion);
      show(jet, now.state.sim_time_s);
    }

    const view = camera as PerspectiveCamera;
    eye(view, {
      jet: models[followed.id].object.quaternion,
      at,
      speed_mps: followed.speed_mps,
      waypoint: nextWaypoint(now.scenario, followed),
      playSpeed: now.playSpeed,
    });
    sky.object.position.copy(view.position);
    sea.moveTo(view.position.clone().add(at));
    layer.current?.draw(labelsOf(now, followed, at, showContacts), view);
  });

  return (
    <>
      <fogExp2 attach="fog" args={[HAZE, 1 / HAZE_M]} />
      <hemisphereLight args={["#cfe2f2", "#3a5266", 1.6]} />
      <directionalLight position={SUN} color="#fff2dd" intensity={2.6} />
      <primitive object={sky.object} />
      <group ref={world}>
        <primitive object={sea.object} />
        <primitive object={jetA.object} />
        <primitive object={jetB.object} />
        <Coast center={scenario.map.center} />
        <Ships scenario={scenario} />
        <Waypoints scenario={scenario} />
      </group>
    </>
  );
}

function nextWaypoint(scenario: Scenario, jet: AircraftSnapshot): Vector3 {
  const course = scenario.task.courses[jet.id] ?? [];
  const waypoint = course[Math.min(jet.waypoint, course.length - 1)] ?? jet;
  return place(scenario.map.center, waypoint, waypoint.alt_m);
}

/** Moves the camera. Fly-by and free have a memory, which is fresh after every change. */
function useEye(kind: CameraKind, follow: AircraftId) {
  const canvas = useThree((state) => state.gl.domElement);
  const camera = useThree((state) => state.camera);
  const flyBy = useRef(new FlyBy());
  const controls = useRef<OrbitControls | null>(null);

  useEffect(() => {
    flyBy.current = new FlyBy();
    if (kind !== "free") return;
    const orbit = new OrbitControls(camera, canvas);
    // Begins where the camera is now, but not from very far away.
    if (camera.position.length() > 400) camera.position.setLength(60);
    camera.up.set(0, 1, 0);
    orbit.minDistance = 10;
    orbit.maxDistance = 250_000;
    orbit.enablePan = false; // the jet stays in the middle
    orbit.zoomSpeed = 2;
    controls.current = orbit;
    return () => {
      controls.current = null;
      orbit.dispose();
    };
  }, [kind, follow, camera, canvas]);

  return (view: PerspectiveCamera, input: CameraInput) => {
    let fov = 50;
    const current: CameraKind = kind;
    if (current === "free") {
      controls.current?.update();
    } else {
      const pose = current === "flyby" ? flyBy.current.pose(input) : FIXED_CAMERAS[current](input);
      view.position.copy(pose.position);
      view.quaternion.copy(pose.rotation as Quaternion);
      fov = pose.fov_deg;
    }
    if (view.fov !== fov) {
      view.fov = fov;
      view.updateProjectionMatrix();
    }
    view.updateMatrixWorld();
  };
}

function useLabels(parent: RefObject<HTMLDivElement | null>) {
  const layer = useRef<LabelLayer | null>(null);
  useEffect(() => {
    if (parent.current === null) return;
    const created = new LabelLayer(parent.current);
    layer.current = created;
    return () => {
      layer.current = null;
      created.clear();
    };
  }, [parent]);
  return layer;
}

function labelsOf(
  { scenario, state }: Moment,
  followed: AircraftSnapshot,
  at: Vector3,
  showContacts: boolean,
): Label[] {
  const { center } = scenario.map;
  const from = (point: { lat: number; lon: number }, alt_m: number) =>
    place(center, point, alt_m).sub(at);
  const list: Label[] = [];
  for (const jet of state.aircraft) {
    const position = from(jet, jet.alt_m);
    const isOther = jet.id !== followed.id;
    const text = isOther ? `${jet.id}  ${distanceText(position.length())}` : jet.id;
    list.push({
      key: `jet-${jet.id}`, kind: "jet", owner: jet.id, position, text, size_m: JET_LENGTH_M,
    });
  }
  for (const contact of showContacts ? followed.contacts : []) {
    const position = from(contact, contact.alt_m);
    list.push({
      key: `contact-${contact.id}`,
      kind: "contact",
      owner: followed.id === "A" ? "B" : "A",
      position,
      text: `${distanceText(position.length())}, ${contact.age_s.toFixed(0)} s ago`,
      size_m: 0,
    });
  }
  const course = scenario.task.courses[followed.id] ?? [];
  course.forEach((waypoint, i) => {
    const position = from(waypoint, waypoint.alt_m);
    const isNext = i === followed.waypoint;
    list.push({
      key: `waypoint-${i}`,
      kind: "waypoint",
      owner: followed.id,
      position,
      text: isNext ? `${i + 1}  ${distanceText(position.length())}` : String(i + 1),
      isDone: i < followed.waypoint,
      size_m: 0,
    });
  });
  for (const ship of scenario.carriers) {
    const owner = ship.supports === "A" || ship.supports === "B" ? ship.supports : null;
    list.push({
      key: `ship-${ship.id}`, kind: "ship", owner, position: from(ship, 70), text: ship.id,
      size_m: 180,
    });
  }
  // The most useful ones first, because they win when two would cover each other.
  const rank = (label: Label) =>
    label.kind === "jet" || label.kind === "contact" ? 0 : label.key === `waypoint-${followed.waypoint}` ? 1 : 2;
  return list.sort((a, b) => rank(a) - rank(b));
}

function Coast({ center }: { center: Scenario["map"]["center"] }) {
  const { lat, lon } = center;
  const model = useModel(useCallback(() => buildCoast({ lat, lon }), [lat, lon]));
  return <primitive object={model.object} />;
}

function Ships({ scenario }: { scenario: Scenario }) {
  return scenario.carriers.map((ship, i) => (
    <Ship
      key={i}
      color={COLORS[ship.supports] ?? PLAIN}
      position={place(scenario.map.center, ship, 0)}
    />
  ));
}

function Ship({ color, position }: { color: string; position: Vector3 }) {
  const model = useModel(useCallback(() => buildShip(color), [color]));
  return <primitive object={model.object} position={position} />;
}

function Waypoints({ scenario }: { scenario: Scenario }) {
  return Object.entries(scenario.task.courses).flatMap(([name, course]) =>
    course.map((waypoint, i) => (
      <Waypoint
        key={`${name}${i}`}
        color={COLORS[name] ?? PLAIN}
        alt_m={waypoint.alt_m}
        radius_m={scenario.task.capture_radius_m}
        position={place(scenario.map.center, waypoint, waypoint.alt_m)}
      />
    )),
  );
}

function Waypoint(props: { color: string; alt_m: number; radius_m: number; position: Vector3 }) {
  const { color, alt_m, radius_m, position } = props;
  const model = useModel(
    useCallback(() => buildWaypoint(color, alt_m, radius_m), [color, alt_m, radius_m]),
  );
  return <primitive object={model.object} position={position} />;
}


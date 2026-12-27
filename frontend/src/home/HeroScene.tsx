// The jet on the start page. It shows no run: it only flies straight ahead for the eye.
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useCallback, useEffect, useRef } from "react";
import { Vector3, type Group, type PerspectiveCamera } from "three";
import { useView } from "../store/view";
import { buildJet } from "../view3d/jet";
import { useModel } from "../view3d/model";
import { buildSea, buildSky, HAZE, HAZE_M, SUN } from "../view3d/world";

const HEIGHT_M = 420;
const SPEED_MPS = 200;
const EYE = new Vector3(-15, 6.5, -16.5);
const WIDE_PX = 900; // from here on, the text stands beside the jet and not above it

interface Props {
  /** False for people who asked their computer for less motion: one still picture. */
  isMoving: boolean;
  /** Called when the first picture is on the screen. */
  onReady(): void;
}

export default function HeroScene({ isMoving, onReady }: Props) {
  const isHigh = useView((state) => state.quality) === "high";
  return (
    <Canvas
      flat
      frameloop={isMoving ? "always" : "demand"}
      dpr={isHigh ? [1, 2] : 0.75}
      gl={{ antialias: isHigh, logarithmicDepthBuffer: true }}
      camera={{ near: 0.3, far: 2_000_000, fov: 38 }}
    >
      <World isMoving={isMoving} onReady={onReady} />
    </Canvas>
  );
}

function World({ isMoving, onReady }: Props) {
  const quality = useView((state) => state.quality);
  const { width, height } = useThree((state) => state.size);
  const camera = useThree((state) => state.camera) as PerspectiveCamera;
  const invalidate = useThree((state) => state.invalidate);
  const world = useRef<Group>(null);
  const time = useRef(0);
  const isReady = useRef(false);
  const sky = useModel(useCallback(() => buildSky(), []));
  const sea = useModel(useCallback(() => buildSea(quality), [quality]));
  const jet = useModel(useCallback(() => buildJet("A", quality), [quality]));

  // Moves the jet to the right, so that the text has the left side.
  useEffect(() => {
    if (width >= WIDE_PX) camera.setViewOffset(width, height, -0.2 * width, 0, width, height);
    else camera.clearViewOffset();
    invalidate();
  }, [camera, width, height, invalidate]);

  useFrame((_, passed_s) => {
    if (world.current === null) return;
    if (isMoving) time.current += Math.min(passed_s, 0.1);
    const t = time.current;
    jet.object.rotation.set(0.03 + 0.02 * Math.sin(t * 0.43), 0, 0.3 + 0.12 * Math.sin(t * 0.31));
    camera.position.copy(EYE).add(new Vector3(Math.sin(t * 0.17), 0.8 * Math.sin(t * 0.23), 0));
    camera.lookAt(0, 0.4, 0);
    const at = new Vector3(0, HEIGHT_M, -SPEED_MPS * t);
    world.current.position.copy(at).negate();
    sea.moveTo(camera.position.clone().add(at));
    sky.object.position.copy(camera.position);
    if (!isReady.current) {
      isReady.current = true;
      requestAnimationFrame(onReady);
    }
  });

  return (
    <>
      <fogExp2 attach="fog" args={[HAZE, 1 / HAZE_M]} />
      <hemisphereLight args={["#cfe2f2", "#3a5266", 1.6]} />
      <directionalLight position={SUN} color="#fff2dd" intensity={2.6} />
      <primitive object={sky.object} />
      <primitive object={jet.object} />
      <group ref={world}>
        <primitive object={sea.object} />
      </group>
    </>
  );
}

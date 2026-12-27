// The player's side. It must not import anything of the spectator's side; a test checks this.
import { useEffect, useState } from "react";
import { clock as timeText } from "../panels/format";
import { useMomentOf } from "../store/moment";
import { delayMeter, playerClock, usePlayer } from "../store/player";
import { CAMERAS, useView, type CameraKind } from "../store/view";
import type { AircraftSnapshot, Scenario } from "../types";
import { CAMERA_NAMES } from "../view3d/cameras";
import { Hud } from "../view3d/Hud";
import { distanceText } from "../view3d/labels";
import { Picture, PictureSettings } from "../view3d/Picture";
import { guideTo } from "./guide";
import { Radar } from "./Radar";

export function PlayerHalf() {
  const scenario = usePlayer((state) => state.scenario);
  const jetId = usePlayer((state) => state.choice.jet);
  const showDelay = useView((state) => state.showDelay);
  const [camera, setCamera] = useState<CameraKind>("chase");
  const jet = useMomentOf(playerClock)?.state.aircraft[0];
  useNextCamera(setCamera);

  return (
    <section className="panel view3d player-half" aria-label="Your view">
      <div className="view3d-tools">
        <div className="choice" role="group" aria-label="Camera">
          {CAMERAS.map((kind) => (
            <button
              key={kind}
              type="button"
              aria-pressed={camera === kind}
              onClick={() => setCamera(kind)}
            >
              {CAMERA_NAMES[kind]}
            </button>
          ))}
        </div>
        <details className="view3d-more">
          <summary>View settings</summary>
          <div>
            <PictureSettings />
            <label className="check">
              <input
                type="checkbox"
                checked={showDelay}
                onChange={(event) => useView.setState({ showDelay: event.target.checked })}
              />
              Key delay
            </label>
          </div>
        </details>
      </div>
      <div className="view3d-picture">
        {scenario !== null && (
          <Picture
            scenario={scenario}
            clock={playerClock}
            camera={camera}
            follow={jetId}
            showContacts
          />
        )}
        {jet && scenario && (
          <>
            <Hud jet={jet} isCockpit={camera === "cockpit"} />
            <GuideView jet={jet} scenario={scenario} />
            <Radar jet={jet} scenario={scenario} />
          </>
        )}
        {showDelay && <DelayView />}
      </div>
    </section>
  );
}

/** C changes the camera. */
function useNextCamera(setCamera: (next: (now: CameraKind) => CameraKind) => void): void {
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.code !== "KeyC" || event.repeat || event.ctrlKey || event.metaKey) return;
      setCamera((now) => CAMERAS[(CAMERAS.indexOf(now) + 1) % CAMERAS.length]!);
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [setCamera]);
}

function GuideView({ jet, scenario }: { jet: AircraftSnapshot; scenario: Scenario }) {
  const course = scenario.task.courses[jet.id] ?? [];
  const finished = usePlayer((state) =>
    state.events.find((event) => event.name === "course_finished"),
  );
  const waypoint = course[jet.waypoint];
  if (!waypoint) {
    if (!finished) return null;
    return (
      <p className="guide guide-done">
        You finished in {timeText(finished.sim_time_s)}. Waiting for the other jet.
      </p>
    );
  }
  const { turn_deg, distance_m, up_m } = guideTo(jet, waypoint);
  const turn = Math.round(turn_deg);
  const up = Math.round(up_m / 10) * 10;
  return (
    <div className="guide" role="group" aria-label="Way to the next waypoint">
      <svg viewBox="-12 -12 24 24" aria-hidden="true">
        <path d="M0-10L7 8 0 4-7 8Z" transform={`rotate(${turn})`} />
      </svg>
      <p>
        <b>
          Waypoint {jet.waypoint + 1} of {course.length}, {distanceText(distance_m)}
        </b>
        <span data-turn={turn}>
          {Math.abs(turn) <= 2 ? "Straight ahead" : `${Math.abs(turn)}° ${turn > 0 ? "right" : "left"}`}
        </span>
        <span data-up={up}>{up === 0 ? "Same height" : `${Math.abs(up)} m ${up > 0 ? "up" : "down"}`}</span>
      </p>
    </div>
  );
}

/** Press a bank key a few times to fill it. */
function DelayView() {
  const [delays, setDelays] = useState(delayMeter.delays);
  useEffect(
    () =>
      // Children subscribe first, so this runs when the picture has just been drawn.
      playerClock.onFrame(({ state }) => {
        const own = state.aircraft[0];
        if (own) delayMeter.drawn(own, performance.now());
      }),
    [],
  );
  useEffect(() => {
    const timer = setInterval(() => setDelays(delayMeter.delays), 500);
    return () => clearInterval(timer);
  }, []);
  const text = (value: number | null) => (value === null ? "–" : `${Math.round(value)} ms`);
  return (
    <dl className="delay" aria-label="Key delay">
      <dt>Key to picture</dt>
      <dd>{text(delays.picture)}</dd>
      <dt>Key to 1° of bank</dt>
      <dd>{text(delays.movement)}</dd>
      <dt>Middle of</dt>
      <dd>{delays.count} presses</dd>
    </dl>
  );
}

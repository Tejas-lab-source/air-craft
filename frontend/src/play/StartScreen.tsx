import { useEffect, useState } from "react";
import { api, messageOf } from "../services/api";
import { usePlayer, type Choice } from "../store/player";
import { useServer } from "../store/server";
import { AIRCRAFT_IDS, type ModelView, type ScenarioInfo } from "../types";
import { deadZone, findGamepad } from "./stick";

const QUICK = "quick_race";

export function StartScreen() {
  const { choice, error, phase, start } = usePlayer();
  const server = useServer((state) => state.state);
  const busy = useServer((state) => state.busy);
  const [scenarios, setScenarios] = useState<ScenarioInfo[] | null>(null);
  const [models, setModels] = useState<ModelView[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const pad = useGamepad(choice.mode === "direct");
  const choose = (change: Partial<Choice>) =>
    usePlayer.setState((state) => ({ choice: { ...state.choice, ...change } }));

  useEffect(() => {
    if (server !== "online") return;
    Promise.all([api.scenarios(), api.models()])
      .then(([list, trained]) => {
        // The quick race first: it is made for this page.
        setScenarios([...list].sort((a, b) => Number(b.id === QUICK) - Number(a.id === QUICK)));
        setModels(trained);
        setLoadError(null);
      })
      .catch((reason: unknown) => setLoadError(messageOf(reason)));
  }, [server]);

  const isPreparing = phase === "preparing";
  const needsPad = choice.mode === "direct" && pad === null;
  return (
    <main className="play-start">
      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          void start();
        }}
      >
        <h1>Race against a pilot</h1>
        <p className="hint">Be the first to pass all your waypoints, in order.</p>
        <fieldset disabled={isPreparing || scenarios === null}>
          <div className="field">
            <label htmlFor="play-scenario">Race</label>
            <select
              id="play-scenario"
              value={choice.scenarioId}
              onChange={(event) => choose({ scenarioId: event.target.value })}
            >
              {scenarios?.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <span className="field-label">Your jet</span>
            <div className="choice" role="group" aria-label="Your jet">
              {AIRCRAFT_IDS.map((id) => (
                <button
                  key={id}
                  type="button"
                  className={`of-${id}`}
                  aria-pressed={choice.jet === id}
                  onClick={() => choose({ jet: id })}
                >
                  Jet {id}
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <label htmlFor="play-opponent">Opponent</label>
            <select
              id="play-opponent"
              value={choice.opponent}
              onChange={(event) => choose({ opponent: event.target.value })}
            >
              <option value="rules">Rules pilot</option>
              {models.map(({ card }) => (
                <option key={card.model_id} value={`model:${card.model_id}`}>
                  {card.model_id} ({card.status})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <span className="field-label">Flying</span>
            <div className="choice" role="group" aria-label="Flying">
              <button
                type="button"
                aria-pressed={choice.mode === "assisted"}
                onClick={() => choose({ mode: "assisted" })}
              >
                Assisted, keyboard
              </button>
              <button
                type="button"
                aria-pressed={choice.mode === "direct"}
                onClick={() => choose({ mode: "direct" })}
              >
                Direct, gamepad
              </button>
            </div>
          </div>
          {choice.mode === "direct" && (
            <PadSetup pad={pad} zone={choice.deadZone} onZone={(zone) => choose({ deadZone: zone })} />
          )}
        </fieldset>
        {(error ?? loadError) !== null && (
          <p className="error-text" role="alert">
            {error ?? loadError}
          </p>
        )}
        {busy !== null && (
          <p className="warning-text">
            The computer is working on {busy}. The race can stutter until that is over.
          </p>
        )}
        {server === "offline" && (
          <p className="error-text">The server does not answer. Start it with start.cmd.</p>
        )}
        <button
          type="submit"
          className="primary"
          disabled={isPreparing || needsPad || scenarios === null || server !== "online"}
        >
          {isPreparing ? "Preparing the race" : "Start race"}
        </button>
      </form>
      <section className="panel" aria-label="Controls">
        <h2>Controls</h2>
        {choice.mode === "assisted" ? <KeyTable /> : <PadTable />}
        <h2>During the race</h2>
        <table className="keys">
          <tbody>
            <Row keys={["P"]} text="Pause or go on" />
            <Row keys={["C"]} text="Next camera" />
          </tbody>
        </table>
        <p className="hint">
          Leaving the window releases all keys and pauses the race, so nothing happens without you.
        </p>
      </section>
    </main>
  );
}

function Row({ keys, text }: { keys: string[]; text: string }) {
  return (
    <tr>
      <th scope="row">
        {keys.map((key) => (
          <kbd key={key}>{key}</kbd>
        ))}
      </th>
      <td>{text}</td>
    </tr>
  );
}

function KeyTable() {
  return (
    <>
      <table className="keys">
        <tbody>
          <Row keys={["←", "A"]} text="Bank and turn left" />
          <Row keys={["→", "D"]} text="Bank and turn right" />
          <Row keys={["↑"]} text="Climb" />
          <Row keys={["↓"]} text="Descend" />
          <Row keys={["W"]} text="Faster" />
          <Row keys={["S"]} text="Slower" />
        </tbody>
      </table>
      <p className="hint">
        Hold a key to turn or climb. Release it and the jet returns gently to level flight. It keeps
        its speed. Short taps are best for small corrections.
      </p>
    </>
  );
}

function PadTable() {
  return (
    <>
      <table className="keys">
        <tbody>
          <Row keys={["Left stick ← →"]} text="Roll" />
          <Row keys={["Left stick back"]} text="Nose up" />
          <Row keys={["Left stick forward"]} text="Nose down" />
          <Row keys={["Right stick ← →"]} text="Rudder" />
          <Row keys={["Right trigger"]} text="More power, with afterburner above half" />
          <Row keys={["Left trigger"]} text="Less power" />
        </tbody>
      </table>
      <p className="hint">
        The stick goes straight to the jet. Nothing levels the wings for you, so this is much harder.
      </p>
    </>
  );
}

/** A picture of the gamepad 10 times a second, or null when there is none. */
function useGamepad(isNeeded: boolean): Gamepad | null {
  const [pad, setPad] = useState<Gamepad | null>(null);
  useEffect(() => {
    if (!isNeeded) return;
    const timer = setInterval(() => setPad(findGamepad()), 100);
    return () => clearInterval(timer);
  }, [isNeeded]);
  return isNeeded ? pad : null;
}

function PadSetup(props: { pad: Gamepad | null; zone: number; onZone(zone: number): void }) {
  const { pad, zone, onZone } = props;
  const place = (axis: number) => 50 + 44 * deadZone(pad?.axes[axis] ?? 0, zone);
  return (
    <div className="pad">
      <div className="field">
        <label htmlFor="dead-zone">Dead zone of the sticks: {Math.round(zone * 100)}%</label>
        <input
          id="dead-zone"
          type="range"
          min={0}
          max={0.4}
          step={0.01}
          value={zone}
          onChange={(event) => onZone(Number(event.target.value))}
        />
        <p className="hint">
          {pad === null
            ? "Connect a gamepad and press one of its buttons."
            : "Let go of the stick. If the dot moves by itself, choose a larger dead zone."}
        </p>
      </div>
      <svg viewBox="0 0 100 100" aria-label="Position of the left stick" role="img">
        <circle cx="50" cy="50" r="46" />
        <circle cx="50" cy="50" r={46 * zone} className="pad-zone" />
        <circle cx={place(0)} cy={place(1)} r="5" className="pad-dot" />
      </svg>
    </div>
  );
}

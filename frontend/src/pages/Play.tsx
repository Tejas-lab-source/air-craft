import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { clock, resultText } from "../panels/format";
import { Keys } from "../play/keys";
import { PlayerHalf } from "../play/PlayerHalf";
import { SpectatorMap } from "../play/SpectatorHalf";
import { StartScreen } from "../play/StartScreen";
import { useMomentOf } from "../store/moment";
import { playerClock, usePlayer } from "../store/player";
import { useReplay } from "../store/replay";
import { AIRCRAFT_IDS } from "../types";

export function Play() {
  const phase = usePlayer((state) => state.phase);
  const hasScenario = usePlayer((state) => state.scenario !== null);

  useEffect(() => {
    useReplay.getState().close(); // the map would show the replay and not the race
    // Leaving the page ends the race: a run without its player would wait for ever.
    return () => void usePlayer.getState().quit();
  }, []);

  if (phase === "choose" || !hasScenario) return <StartScreen />;
  return <Race />;
}

function Race() {
  const { phase, run, pauseReason, isLost, count, error, pause, resume, restart, finish, quit } =
    usePlayer();
  const time = useMomentOf(playerClock)?.state.sim_time_s ?? 0;
  const [showsMap, setShowsMap] = useState(true);
  useFlyingKeys();
  useFocusGuard();
  const isOver = phase === "result";

  return (
    <main className={showsMap ? "play" : "play play-alone"}>
      <header className="play-bar">
        <output className="run-clock">{clock(time)}</output>
        {phase === "paused" ? (
          <button type="button" className="primary" onClick={resume}>
            Resume
          </button>
        ) : (
          <button
            type="button"
            className="primary"
            disabled={phase !== "racing"}
            onClick={() => pause("You paused the race.")}
          >
            Pause
          </button>
        )}
        <button type="button" disabled={phase === "preparing"} onClick={() => void restart()}>
          Restart
        </button>
        <button type="button" disabled={isOver || phase === "preparing"} onClick={finish}>
          End race
        </button>
        <button type="button" onClick={() => void quit()}>
          New race
        </button>
        <span className="play-bar-right">
          <button type="button" onClick={() => setShowsMap(!showsMap)}>
            {showsMap ? "Hide map" : "Show map"}
          </button>
          <button
            type="button"
            onClick={() => window.open("/spectate", "air-craft-map", "popup,width=1000,height=760")}
          >
            Open map in second window
          </button>
        </span>
      </header>
      <PlayerHalf />
      {showsMap && <SpectatorMap runId={run?.run_id ?? null} />}

      {phase === "preparing" && <Cover title="Preparing the race" />}
      {phase === "countdown" && (
        <div className="countdown" role="status">
          {count}
        </div>
      )}
      {phase === "paused" && (
        <Cover title="Paused" text={pauseReason}>
          <button type="button" className="primary" autoFocus onClick={resume}>
            Resume
          </button>
          <p className="hint">All keys are released. The race resumes after a countdown.</p>
        </Cover>
      )}
      {isLost && !isOver && (
        <Cover title="Connection lost" text="The race waits for you. Trying to connect again." />
      )}
      {error !== null && !isOver && <p className="play-error error-text">{error}</p>}
      {isOver && <Result />}
    </main>
  );
}

function Cover(props: { title: string; text?: string | null; children?: React.ReactNode }) {
  return (
    <div className="play-cover" role="alertdialog" aria-label={props.title}>
      <div className="panel">
        <h2>{props.title}</h2>
        {props.text && <p>{props.text}</p>}
        {props.children}
      </div>
    </div>
  );
}

function Result() {
  const { run, choice, error, restart, quit } = usePlayer();
  const { loading, open, error: replayError } = useReplay();
  const navigate = useNavigate();
  const result = run?.result;
  const watch = async () => {
    if (run === null) return;
    await open(run.run_id);
    if (useReplay.getState().recording !== null) void navigate("/simulate");
  };
  const title =
    result?.winner == null ? "Race over" : result.winner === choice.jet ? "You won" : "You lost";
  return (
    <Cover
      title={title}
      text={error ?? (result ? resultText(result.reason, result.winner) : null)}
    >
      {result && (
        <table className="result">
          <thead>
            <tr>
              <th />
              {AIRCRAFT_IDS.map((id) => (
                <th key={id} className={`of-${id}`}>
                  Jet {id}
                  <small>{id === choice.jet ? "You" : opponentName(choice.opponent)}</small>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <ResultRow name="Time">
              {(jet) => (jet.finished ? clock(jet.time_s) : "Not finished")}
            </ResultRow>
            <ResultRow name="Waypoints">
              {(jet) => `${jet.waypoints_reached} of ${jet.waypoints_total}`}
            </ResultRow>
            <ResultRow name="Fuel used">{(jet) => `${jet.fuel_used_kg.toFixed(0)} kg`}</ResultRow>
          </tbody>
        </table>
      )}
      {replayError !== null && <p className="error-text">{replayError}</p>}
      <div className="buttons">
        <button type="button" className="primary" autoFocus onClick={() => void restart()}>
          Race again
        </button>
        <button
          type="button"
          disabled={!result || loading !== null}
          onClick={() => void watch()}
        >
          {loading === null ? "Watch the replay" : "Loading"}
        </button>
        <button type="button" onClick={() => void quit()}>
          Choose another race
        </button>
      </div>
    </Cover>
  );
}

const opponentName = (key: string) => (key === "rules" ? "Rules pilot" : key.replace("model:", ""));

type JetResult = NonNullable<NonNullable<ReturnType<typeof usePlayer.getState>["run"]>["result"]>["aircraft"][number];

function ResultRow(props: { name: string; children: (jet: JetResult) => string }) {
  const jets = usePlayer((state) => state.run?.result?.aircraft) ?? [];
  return (
    <tr>
      <th scope="row">{props.name}</th>
      {AIRCRAFT_IDS.map((id) => {
        const jet = jets.find((entry) => entry.id === id);
        return <td key={id}>{jet ? props.children(jet) : "–"}</td>;
      })}
    </tr>
  );
}

/** Arrow keys and WASD fly the jet, and P pauses. */
function useFlyingKeys(): void {
  useEffect(() => {
    const down = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const { phase, pause, resume, press } = usePlayer.getState();
      if (event.code === "KeyP" && !event.repeat) {
        if (phase === "paused") resume();
        else pause("You paused the race.");
      }
      if (!Keys.isFlying(event.code)) return;
      event.preventDefault(); // the arrow keys would scroll the page or move a slider
      if (!event.repeat) press(event.code, event.timeStamp);
    };
    const up = (event: KeyboardEvent) => usePlayer.getState().release(event.code);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, []);
}

/** Without the focus, the page does not hear when a key goes up. */
function useFocusGuard(): void {
  useEffect(() => {
    const leave = () => usePlayer.getState().pause("You left this window.");
    const hide = () => document.hidden && leave();
    const close = () => usePlayer.getState().finish();
    window.addEventListener("blur", leave);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", close);
    return () => {
      window.removeEventListener("blur", leave);
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", close);
    };
  }, []);
}

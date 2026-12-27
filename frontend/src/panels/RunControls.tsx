import { useState } from "react";
import { ApiError, api, messageOf } from "../services/api";
import { useLive } from "../store/live";
import { useSetup, whyNotReady } from "../store/setup";
import { STATE_TEXT, clock, resultText } from "./format";
import { useLatest } from "./JetPanel";

const SPEEDS = [0.5, 1, 2, 4, 8];

export function RunControls() {
  const hasRun = useLive((state) => state.scenario !== null);
  return (
    <section className="panel controls" aria-label="Run controls">
      {hasRun ? <DuringRun /> : <BeforeRun />}
    </section>
  );
}

function BeforeRun() {
  const setup = useSetup();
  const [error, setError] = useState<string | null>(null);
  const problem = whyNotReady(setup);

  const start = async () => {
    setError(null);
    const request = await setup.prepareRun();
    const { scenario } = useSetup.getState();
    if (request === null || scenario === null) return; // the setup panel shows why
    useSetup.setState({ busy: "starting" });
    try {
      await useLive.getState().watch(await api.startRun(request), scenario);
    } catch (reason) {
      const isBusy = reason instanceof ApiError && reason.code === "run_active";
      setError(isBusy ? "Another run is still going on. Stop it first." : messageOf(reason));
    } finally {
      useSetup.setState({ busy: null });
    }
  };

  return (
    <>
      <button
        type="button"
        className="primary"
        disabled={problem !== null || setup.busy !== null}
        onClick={() => void start()}
      >
        {setup.busy === "starting" ? "Starting" : "Start race"}
      </button>
      <Speeds value={setup.speed} onChoose={(speed) => useSetup.setState({ speed })} />
      <p className={error === null ? "hint" : "error-text"} role="status">
        {error ?? problem ?? "Ready"}
      </p>
    </>
  );
}

function DuringRun() {
  const { connection, status, run, error, send, leave } = useLive();
  const snapshot = useLatest();
  const state = status?.state ?? "starting";
  const isOver = connection === "ended" || connection === "gone";
  const canCommand = connection === "open";
  const result = run?.result;
  return (
    <>
      {isOver ? (
        <button type="button" className="primary" onClick={leave}>
          Back to setup
        </button>
      ) : (
        <>
          {state === "paused" ? (
            <button
              type="button"
              className="primary"
              disabled={!canCommand}
              onClick={() => send({ type: "resume" })}
            >
              Resume
            </button>
          ) : (
            <button
              type="button"
              className="primary"
              disabled={!canCommand || state !== "running"}
              onClick={() => send({ type: "pause" })}
            >
              Pause
            </button>
          )}
          <button type="button" disabled={!canCommand} onClick={() => send({ type: "stop" })}>
            Stop
          </button>
        </>
      )}
      <output className="run-clock">{clock(snapshot?.sim_time_s ?? 0)}</output>
      {!isOver && (
        <Speeds
          value={status?.speed ?? run?.speed ?? 1}
          disabled={!canCommand}
          onChoose={(speed) => send({ type: "set_speed", speed })}
        />
      )}
      <p role="status">
        <b className={`state state-${connection === "gone" ? "failed" : state}`}>
          {connection === "gone" ? "Lost" : STATE_TEXT[state]}
        </b>
        {result && ` ${resultText(result.reason, result.winner)}`}
        {run?.afterburner === false && !isOver && <span className="hint"> No afterburner</span>}
        {status?.slower_than_real_time && !isOver && (
          <span className="warning-text"> This computer is too slow for this speed</span>
        )}
        {error !== null && <span className="error-text"> {error}</span>}
      </p>
    </>
  );
}

function Speeds(props: { value: number; disabled?: boolean; onChoose(speed: number): void }) {
  return (
    <div className="speeds" role="group" aria-label="Speed">
      {SPEEDS.map((speed) => (
        <button
          key={speed}
          type="button"
          disabled={props.disabled}
          aria-pressed={props.value === speed}
          onClick={() => props.onChoose(speed)}
        >
          {speed}×
        </button>
      ))}
    </div>
  );
}

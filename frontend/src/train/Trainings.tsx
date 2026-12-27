import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { API_URL, api, messageOf } from "../services/api";
import type { ProgressLine, TrainingView } from "../types";
import { Curves } from "./Curves";
import { TRAINING_STATUS, count, duration } from "./text";
import { useFetched } from "./useFetched";

const EVERY_MS = 2000;

export function Trainings() {
  const { data: trainings, error } = useFetched(api.trainings, EVERY_MS);
  if (error !== null && trainings === null) return <p className="error-text">{error}</p>;
  if (trainings === null) return <p className="hint loading">Loading trainings</p>;
  if (trainings.length === 0) {
    return (
      <p className="hint">
        No training on this computer yet. <Link to="/train/new">Start one</Link>.
      </p>
    );
  }
  const order = (view: TrainingView) => Number(view.job.status === "running");
  return (
    <ul className="trainings">
      {[...trainings].sort((a, b) => order(b) - order(a)).map((view) => (
        <li key={view.job.job_id} className="panel">
          <Link to={`/train/trainings/${view.job.job_id}`}>{view.job.job_id}</Link>
          <b className={`training-${view.job.status}`}>{TRAINING_STATUS[view.job.status]}</b>
          <Bar view={view} />
          <span className="hint">{view.job.note}</span>
        </li>
      ))}
    </ul>
  );
}

function Bar({ view }: { view: TrainingView }) {
  const total = view.job.config.total_steps;
  return (
    <span className="training-bar">
      <progress value={view.steps} max={total} aria-label="Progress" />
      {count(view.steps)} of {count(total)} decisions
    </span>
  );
}

/** All lines so far, and new ones while it runs. */
function useProgress(id: string, isRunning: boolean): ProgressLine[] {
  const [lines, setLines] = useState<ProgressLine[]>([]);
  useEffect(() => {
    let isWanted = true;
    if (!isRunning) {
      void api.trainingProgress(id).then(
        (all) => isWanted && setLines(all),
        () => undefined, // the page above shows that the server is away
      );
      return () => {
        isWanted = false;
      };
    }
    // Hundreds of old lines arrive at once, so they are shown together.
    let all: ProgressLine[] = [];
    let isNew = false;
    let socket: WebSocket;
    let again: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      all = [];
      socket = new WebSocket(`${API_URL.replace(/^http/, "ws")}/api/training-jobs/${id}/live`);
      socket.onmessage = (event: MessageEvent<string>) => {
        const line = JSON.parse(event.data) as ProgressLine;
        if (line.type === "reset") all = [];
        else all.push(line);
        isNew = true;
      };
      socket.onclose = () => {
        if (isWanted) again = setTimeout(connect, 2000);
      };
    };
    connect();
    const show = setInterval(() => {
      if (!isNew) return;
      isNew = false;
      setLines([...all]);
    }, 300);
    return () => {
      isWanted = false;
      clearTimeout(again);
      clearInterval(show);
      socket.close();
    };
  }, [id, isRunning]);
  return lines;
}

/** Nothing new for a minute after a check: the finished pilot flies its 100 courses. This is also
 * known to somebody who opens the page later, and the measured speed would mean nothing. */
function isLastCheck({ steps, last_validation: check }: TrainingView): boolean {
  return check != null && check.steps === steps && Date.now() / 1000 - Number(check.at) > 60;
}

export function TrainingDetails() {
  const id = useParams().id ?? "";
  const load = useCallback(
    async () => {
      const found = (await api.trainings()).find((entry) => entry.job.job_id === id);
      if (!found) throw new Error(`There is no training "${id}".`);
      return found;
    },
    [id],
  );
  const { data: view, error, reload } = useFetched(load, EVERY_MS);
  const status = view?.job.status;
  const lines = useProgress(id, status === "running");
  const [asked, setAsked] = useState<"pause" | "stop" | null>(null);
  const [refused, setRefused] = useState<string | null>(null);

  if (view === null) {
    return error === null ? (
      <p className="hint loading">Loading the training</p>
    ) : (
      <p className="error-text">{error}</p>
    );
  }
  const control = async (action: "pause" | "resume" | "stop") => {
    setRefused(null);
    setAsked(action === "resume" ? null : action);
    try {
      await api.controlTraining(id, action);
    } catch (reason) {
      setRefused(messageOf(reason));
      setAsked(null);
    }
    await reload();
  };
  const { job, steps, steps_per_second, seconds_left, has_model } = view;
  const isRunning = status === "running";
  const total = job.config.total_steps;
  const isAtEnd = isRunning && (steps >= total || (asked === "stop" && lines.at(-1)?.type === "validation") || isLastCheck(view));
  return (
    <>
      <section className="panel details-part">
        <header className="details-head">
          <h2>{id}</h2>
          <b className={`training-${job.status}`}>{TRAINING_STATUS[job.status]}</b>
          <span className="hint">
            Stage {job.stage}, reward version {job.waypoint_reward_version ?? "unknown"}, from{" "}
            {job.parent_model ?? "zero"}
          </span>
        </header>
        <Bar view={view} />
        <p role="status">
          {isAtEnd && "Checking the best copy on 100 courses. This takes some minutes."}
          {isRunning && !isAtEnd && asked === null && (
            <>
              {seconds_left === null || steps_per_second === null
                ? "Measuring the speed. The time left appears after a few updates."
                : `About ${duration(seconds_left)} left, at ${count(Math.round(steps_per_second))} decisions per second.`}
            </>
          )}
          {isRunning && !isAtEnd && asked === "pause" && "It pauses after this update."}
          {isRunning && !isAtEnd && asked === "stop" && "It stops after this update."}
          {status === "paused" && "Everything is saved. You can resume it at any time."}
          {status === "failed" && "It ended with an error. You can resume it from the last saved copy."}
        </p>
        <div className="buttons">
          {isRunning && (
            <>
              <button type="button" disabled={asked !== null} onClick={() => void control("pause")}>
                Pause
              </button>
              <button type="button" disabled={asked === "stop"} onClick={() => void control("stop")}>
                Stop and keep the best copy
              </button>
            </>
          )}
          {!isRunning && status !== "finished" && (
            <button type="button" className="primary" onClick={() => void control("resume")}>
              {status === "stopped" ? "Train longer" : "Resume"}
            </button>
          )}
          {!isRunning && has_model && (
            <Link className="button primary" to={`/train/models/${id}`}>
              Open the model
            </Link>
          )}
        </div>
        {refused !== null && <p className="error-text">{refused}</p>}
        <p className="hint">
          You can close this page. The training goes on as long as the server runs. If you close the
          server window, it pauses.
        </p>
        <p className="warning-text">
          A high reward here is not proof. Evaluate the model when it is finished.
        </p>
      </section>
      <section className="panel details-part">
        {lines.length === 0 ? (
          <p className="hint">The first values appear after the first update.</p>
        ) : (
          <Curves lines={lines} />
        )}
      </section>
    </>
  );
}

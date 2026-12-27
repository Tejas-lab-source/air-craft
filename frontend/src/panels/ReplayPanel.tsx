import { useEffect } from "react";
import { useReplay } from "../store/replay";
import { AIRCRAFT_IDS, type RecordingInfo, type RunRequest } from "../types";
import { Group } from "./fields";
import { clock, resultText } from "./format";

function pilotName(pilots: RunRequest["pilots"], id: (typeof AIRCRAFT_IDS)[number]): string {
  const pilot = pilots[id];
  if (!pilot) return "–";
  if (pilot.type === "model") return pilot.model_id;
  return pilot.type === "human" ? "Human" : "Rules pilot";
}

/** Runs of the page have their date in the name. Others have a name that somebody chose. */
export function recordingDate(run_id: string): string {
  const found = /-(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)\d\d-\d{3}$/.exec(run_id);
  if (!found) return run_id;
  const [year, month, day, hour, minute] = found.slice(1).map(Number) as number[];
  const date = new Date(year!, month! - 1, day, hour, minute);
  return date.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
}

export function RecordingList() {
  const { list, error, loadList } = useReplay();
  useEffect(() => void loadList(), [loadList]);
  return (
    <Group title="Recordings">
      {error !== null && <p className="error-text">{error}</p>}
      {list === null && error === null && <p className="hint loading">Loading recordings</p>}
      {list?.length === 0 && <p className="hint">No recordings yet. Every race is recorded.</p>}
      <RecordingButtons list={list ?? []} />
    </Group>
  );
}

export function RecordingButtons(props: { list: RecordingInfo[]; onOpened?(): void }) {
  const { loading, open, recording } = useReplay();
  const choose = async (id: string) => {
    await open(id);
    if (useReplay.getState().recording?.header.run_id === id) props.onOpened?.();
  };
  return (
    <ul className="recordings">
      {props.list.map((entry) => (
        <li key={entry.run_id}>
          <button
            type="button"
            disabled={loading !== null}
            aria-current={recording?.header.run_id === entry.run_id}
            onClick={() => void choose(entry.run_id)}
          >
            <RecordingText entry={entry} isLoading={loading === entry.run_id} />
          </button>
        </li>
      ))}
    </ul>
  );
}

function RecordingText({ entry, isLoading }: { entry: RecordingInfo; isLoading: boolean }) {
  return (
    <>
      <span>{entry.scenario}</span>
      <span className="versus">
        <b className="of-A">{pilotName(entry.pilots, "A")}</b>
        <b className="of-B">{pilotName(entry.pilots, "B")}</b>
      </span>
      <small className={isLoading ? "loading" : ""}>
        {isLoading ? "Opening" : recordingDate(entry.run_id)}
      </small>
    </>
  );
}

/** Takes the place of the setup while a recording is open. */
export function ReplayPanel() {
  const recording = useReplay((state) => state.recording);
  if (recording === null) return null;
  const { header, result, end_s } = recording;
  return (
    <section className="panel setup" aria-label="Replay">
      <header>
        <h2>Replay</h2>
        <span className="badge">{recordingDate(header.run_id)}</span>
      </header>
      <div className="setup-body">
        <Group title={header.scenario.name}>
          <p>
            {result === null
              ? "This recording was cut off before the end."
              : resultText(result.reason, result.winner)}
          </p>
          <dl className="facts">
            <dt>Jet A</dt>
            <dd className="of-A">{pilotName(header.pilots, "A")}</dd>
            <dt>Jet B</dt>
            <dd className="of-B">{pilotName(header.pilots, "B")}</dd>
            <dt>Length</dt>
            <dd>{clock(end_s)}</dd>
            <dt>Seed</dt>
            <dd>{header.seed}</dd>
            <dt>Afterburner</dt>
            <dd>{header.afterburner ? "allowed" : "not allowed"}</dd>
          </dl>
        </Group>
        <RecordingList />
      </div>
    </section>
  );
}

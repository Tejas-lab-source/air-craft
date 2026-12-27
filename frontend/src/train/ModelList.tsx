import { useState } from "react";
import { Link } from "react-router";
import { api } from "../services/api";
import type { ModelView } from "../types";
import { STATUS_HELP, STATUS_NAME, day, judgement } from "./text";
import { useFetched } from "./useFetched";

const TASKS = { hold: "Hold", waypoints: "Waypoints" };

type Column = "name" | "task" | "stage" | "status" | "reward" | "score" | "fuel" | "date";

const COLUMNS: { id: Column; title: string; value: (model: ModelView) => string | number | null }[] = [
  { id: "name", title: "Name", value: (m) => m.card.model_id },
  { id: "task", title: "Task", value: (m) => m.card.task },
  { id: "stage", title: "Stage", value: (m) => m.card.stage },
  { id: "status", title: "Status", value: (m) => m.card.status },
  { id: "reward", title: "Reward version", value: (m) => m.reward_version },
  { id: "score", title: "Score", value: (m) => judgement(m)?.score ?? null },
  { id: "fuel", title: "Honest fuel", value: (m) => judgement(m)?.honest_fuel_kg ?? null },
  { id: "date", title: "Date", value: (m) => m.date },
];

/** Models without a value always come last, in both directions. */
export function sorted(models: ModelView[], column: Column, isDown: boolean): ModelView[] {
  const { value } = COLUMNS.find((entry) => entry.id === column)!;
  return [...models].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    const order = typeof x === "number" ? x - Number(y) : x.localeCompare(String(y));
    return isDown ? -order : order;
  });
}

export function ModelList() {
  const { data: models, error } = useFetched(api.models, 5000);
  const [column, setColumn] = useState<Column>("date");
  const [isDown, setIsDown] = useState(true);
  const [text, setText] = useState("");
  const [task, setTask] = useState("");
  const [status, setStatus] = useState("");

  const choose = (id: Column) => {
    setIsDown(id === column ? !isDown : id === "score" || id === "date");
    setColumn(id);
  };
  const shown = sorted(models ?? [], column, isDown).filter(
    ({ card }) =>
      card.model_id.toLowerCase().includes(text.toLowerCase()) &&
      (task === "" || card.task === task) &&
      (status === "" || card.status === status),
  );
  return (
    <>
      <div className="filters">
        <input
          className="box text"
          type="search"
          aria-label="Search by name"
          placeholder="Search by name"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <select aria-label="Task" value={task} onChange={(event) => setTask(event.target.value)}>
          <option value="">Every task</option>
          <option value="hold">Hold</option>
          <option value="waypoints">Waypoints</option>
        </select>
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Every status</option>
          <option value="candidate">Candidate</option>
          <option value="accepted">Accepted</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>
      {error !== null && <p className="error-text">{error}</p>}
      {models === null && error === null && <p className="hint loading">Loading models</p>}
      {models?.length === 0 && (
        <p className="hint">
          No models yet. Unpack air-craft-models.zip into the data folder, or{" "}
          <Link to="/train/new">train one</Link>.
        </p>
      )}
      {models !== null && models.length > 0 && (
        <div className="panel table-panel">
          <table className="models">
            <thead>
              <tr>
                {COLUMNS.map(({ id, title }) => (
                  <th
                    key={id}
                    aria-sort={id === column ? (isDown ? "descending" : "ascending") : undefined}
                  >
                    <button type="button" onClick={() => choose(id)}>
                      {title} {id === column && (isDown ? "↓" : "↑")}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((model) => (
                <Row key={model.card.model_id} model={model} />
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="hint">No model fits these filters.</p>}
        </div>
      )}
      <dl className="status-help">
        {(["candidate", "accepted", "rejected"] as const).map((name) => (
          <div key={name}>
            <dt className={`status-${name}`}>{STATUS_NAME[name]}</dt>
            <dd>{STATUS_HELP[name]}</dd>
          </div>
        ))}
        <div>
          <dt>Score</dt>
          <dd>
            Points per flight on the 100 check courses, with the reward version that judges all models.
            Honest fuel is what the thrust really needs, so pumping the throttle does not hide it.
          </dd>
        </div>
      </dl>
    </>
  );
}

function Row({ model }: { model: ModelView }) {
  const { card } = model;
  const result = judgement(model);
  return (
    <tr>
      <td>
        <Link to={`/train/models/${card.model_id}`}>{card.model_id}</Link>
      </td>
      <td>{TASKS[card.task]}</td>
      <td>{card.stage}</td>
      <td className={`status-${card.status}`}>{STATUS_NAME[card.status]}</td>
      <td>{model.reward_version}</td>
      <td>
        {model.evaluating ? "Evaluating" : (result?.score.toFixed(1) ?? <NotYet hasOld={card.evaluations.length > 0} />)}
      </td>
      <td>{result?.honest_fuel_kg == null ? "–" : `${result.honest_fuel_kg.toFixed(0)} kg`}</td>
      <td>{day(model.date)}</td>
    </tr>
  );
}

const NotYet = ({ hasOld }: { hasOld: boolean }) => (
  <span className="hint" title={hasOld ? "Judged with an older reward version" : undefined}>
    {hasOld ? "Evaluate again" : "Not evaluated"}
  </span>
);

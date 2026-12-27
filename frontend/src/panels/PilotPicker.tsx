import { useSetup } from "../store/setup";
import { AIRCRAFT_IDS, type AircraftId, type ModelView } from "../types";
import { STATUS_NAME, judgement } from "../train/text";
import { Group } from "./fields";

const TASKS = { hold: "Hold", waypoints: "Waypoints" };

const scoreOf = (model: ModelView) => judgement(model)?.score.toFixed(1) ?? "–";

export function PilotPicker() {
  const models = useSetup((state) => state.models);
  const pilots = useSetup((state) => state.pilots);
  const choose = (id: AircraftId, key: string) =>
    useSetup.setState({ pilots: { ...pilots, [id]: key } });
  const cells = (key: string, name: string) =>
    AIRCRAFT_IDS.map((id) => (
      <td key={id}>
        <input
          type="radio"
          name={`pilot-${id}`}
          className={`radio-${id}`}
          aria-label={`Jet ${id}: ${name}`}
          checked={pilots[id] === key}
          onChange={() => choose(id, key)}
        />
      </td>
    ));
  const usesModel = Object.values(pilots).some((key) => key.startsWith("model:"));
  return (
    <Group title="Pilots">
      <table className="pilots">
        <thead>
          <tr>
            <th>Pilot</th>
            <th>Task</th>
            <th>Score</th>
            <th>Status</th>
            <th className="of-A">A</th>
            <th className="of-B">B</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Rules pilot</td>
            <td>Waypoints</td>
            <td>–</td>
            <td>Built in</td>
            {cells("rules", "Rules pilot")}
          </tr>
          {models?.map((model) => (
            <tr key={model.card.model_id}>
              <td>{model.card.model_id}</td>
              <td>{TASKS[model.card.task]}</td>
              <td>{scoreOf(model)}</td>
              <td className={`status-${model.card.status}`}>{STATUS_NAME[model.card.status]}</td>
              {cells(`model:${model.card.model_id}`, model.card.model_id)}
            </tr>
          ))}
        </tbody>
      </table>
      {models === null && <p className="hint loading">Loading models</p>}
      {models?.length === 0 && (
        <p className="hint">No trained models found in data/models. The rules pilot always works.</p>
      )}
      {usesModel && (
        <p className="hint">
          A model that was trained without afterburner makes both jets fly without it.
        </p>
      )}
    </Group>
  );
}

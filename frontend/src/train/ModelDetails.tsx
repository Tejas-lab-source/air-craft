import { useCallback, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, messageOf } from "../services/api";
import { useReplay } from "../store/replay";
import { useSetup } from "../store/setup";
import type { ModelView, ProgressLine, TrainingOptions } from "../types";
import { Curves } from "./Curves";
import { STATUS_HELP, STATUS_NAME, count, day, judgement, pilotName, signed } from "./text";
import { useFetched } from "./useFetched";
import { WorkView, useWork } from "./WorkView";

export function ModelDetails() {
  const id = useParams().id ?? "";
  const navigate = useNavigate();
  const { data: model, error, reload } = useFetched(useCallback(() => api.model(id), [id]), 3000);
  const { data: options } = useFetched(api.trainingOptions);
  // The training may have happened on another computer, and then its curves are there.
  const { data: lines } = useFetched(
    useCallback(
      () =>
        api.trainingProgress(id).catch((reason: unknown): ProgressLine[] => {
          if (reason instanceof ApiError) return [];
          throw reason;
        }),
      [id],
    ),
  );
  if (error !== null && model === null) return <p className="error-text">{error}</p>;
  if (model === null) return <p className="hint loading">Loading the model</p>;

  const { card } = model;
  const watch = () => {
    useSetup.setState({ pilots: { A: `model:${id}`, B: "rules" } });
    useReplay.getState().close(); // it would hide the setup
    void navigate("/simulate");
  };
  return (
    <>
      <header className="details-head">
        <h2>{id}</h2>
        <b className={`status-${card.status}`}>{STATUS_NAME[card.status]}</b>
        <span className="hint">{STATUS_HELP[card.status]}</span>
        <button type="button" className="primary" onClick={watch}>
          Watch it fly
        </button>
      </header>
      <div className="details">
        <Judgement model={model} onChange={reload} />
        <Facts model={model} options={options} />
      </div>
      <section className="panel details-part">
        <h3>Training curves</h3>
        <p className="warning-text">
          A high reward in training is not proof. Only the evaluation decides.
        </p>
        {lines === null && <p className="hint loading">Loading the curves</p>}
        {lines?.length === 0 && (
          <p className="hint">The curves are on the computer where this model was trained.</p>
        )}
        {lines !== null && lines.length > 0 && <Curves lines={lines} />}
      </section>
    </>
  );
}

function Judgement({ model, onChange }: { model: ModelView; onChange(): Promise<void> }) {
  const { card } = model;
  const id = card.model_id;
  const [error, setError] = useState<string | null>(null);
  const work = useWork();
  const result = judgement(model);
  const run = async (action: (id: string) => Promise<unknown>) => {
    setError(null);
    try {
      await action(id);
    } catch (reason) {
      setError(messageOf(reason));
    }
    await onChange();
  };
  const passes = result !== null && result.decisions.every((decision) => decision.accepted);
  const wanted = passes ? "accepted" : "rejected";
  const isMine = work?.kind === "evaluation" && work.name === id;

  return (
    <section className="panel details-part" aria-label="Evaluation">
      <h3>Evaluation</h3>
      {result === null ? (
        <p>
          {card.evaluations.length === 0
            ? "Nobody has judged this model yet."
            : "Its last evaluation used an older reward version, so it does not count any more."}
        </p>
      ) : (
        <>
          <p className={passes ? "verdict ok-text" : "verdict error-text"}>
            {passes ? "It passes, so it can be accepted." : "It does not pass, so it cannot be accepted."}
          </p>
          {result.decisions.map((decision) => (
            <div key={decision.baseline}>
              <p>
                Against the {pilotName(decision.baseline).toLowerCase()}:{" "}
                <b>{result.score.toFixed(1)}</b> to{" "}
                <b>{result.baseline_scores[decision.baseline]?.toFixed(1)}</b> points,{" "}
                {signed(decision.score_difference.mean)}
              </p>
              <ul className="reasons">
                {decision.reasons.map((reason) => {
                  const isGood = reason.startsWith("yes: ");
                  return (
                    <li key={reason} className={isGood ? "" : "error-text"}>
                      <b>{isGood ? "✓" : "✗"}</b> {reason.replace(/^(yes|NO): /, "")}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
          <p className="hint">Gate of the stage: {result.gate}</p>
        </>
      )}
      {isMine && work && <WorkView work={work} />}
      {(error ?? model.evaluation_error) !== null && (
        <p className="error-text">{error ?? model.evaluation_error}</p>
      )}
      <div className="buttons">
        <button type="button" disabled={work !== null} onClick={() => void run(api.evaluate)}>
          {result === null ? "Evaluate on 100 courses" : "Evaluate again"}
        </button>
        {result !== null && card.status !== wanted && (
          <button
            type="button"
            className="primary"
            disabled={work !== null}
            onClick={() => void run(api.decide)}
          >
            {passes ? "Accept this model" : "Reject this model"}
          </button>
        )}
      </div>
      <p className="hint">
        The courses are kept for judging, so no pilot trains on them. The final test, which counts only
        once, cannot be started on this page.
      </p>
    </section>
  );
}

function Facts({ model, options }: { model: ModelView; options: TrainingOptions | null }) {
  const { card } = model;
  const { config } = card.training;
  const stage = options?.stages.find((entry) => entry.id === card.stage);
  const reward = options?.rewards.find((entry) => entry.version === model.reward_version);
  const facts: [string, React.ReactNode][] = [
    ["Learned", `Stage ${card.stage}${stage ? `, ${stage.title.toLowerCase()}` : ""}`],
    [
      "Started from",
      card.parent_model === null ? (
        "nothing"
      ) : (
        <Link to={`/train/models/${card.parent_model}`}>{card.parent_model}</Link>
      ),
    ],
    [
      "Reward",
      `Version ${model.reward_version}${card.task === "waypoints" && reward ? `, ${reward.name}` : ""}`,
    ],
    ["Learned from", `${count(card.steps)} decisions`],
    ["Saved", day(model.date)],
    ["Afterburner", card.afterburner ? "allowed" : "not allowed"],
    ["Note", card.training.note || "–"],
  ];
  return (
    <section className="panel details-part" aria-label="About this model">
      <h3>About this model</h3>
      <dl className="facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <details className="fold">
        <summary>
          What it sees: {options?.inputs.reduce((sum, group) => sum + group.count, 0) ?? 42} numbers
        </summary>
        <ul className="inputs">
          {options?.inputs.map((group) => (
            <li key={group.name}>
              <b>
                {group.name} ({group.count})
              </b>{" "}
              {group.help}
            </li>
          ))}
        </ul>
        <p className="hint">Other inputs would need a new model. This one can only read these.</p>
      </details>
      <details className="fold">
        <summary>Settings of its training</summary>
        <dl className="facts">
          {options?.settings.map((option) => (
            <div key={option.name}>
              <dt title={option.help}>{option.label}</dt>
              <dd>{count(Number(config[option.name as keyof typeof config]))}</dd>
            </div>
          ))}
          <div>
            <dt>Network</dt>
            <dd>{config.policy_layers.join(" and ")} neurons</dd>
          </div>
        </dl>
      </details>
    </section>
  );
}

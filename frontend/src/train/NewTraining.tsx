import { useId, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError, api, messageOf } from "../services/api";
import type { TrainingOptions, TrainingView } from "../types";
import { duration } from "./text";
import { useFetched } from "./useFetched";

type Texts = Record<string, string>;

interface Limits {
  min: number;
  max: number;
  type?: "integer" | "number";
}

const exact = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 8 });

/** The mistake in a typed number, or null. The server checks everything again. */
export function mistakeIn(text: string, { min, max, type }: Limits): string | null {
  const value = text.trim() === "" ? Number.NaN : Number(text);
  if (!Number.isFinite(value)) return "Enter a number";
  if (type === "integer" && !Number.isInteger(value)) return "Enter a whole number";
  if (value < min || value > max) return `Must be from ${exact(min)} to ${exact(max)}`;
  return null;
}

export function NewTraining() {
  const { data: options, error } = useFetched(api.trainingOptions);
  const { data: trainings } = useFetched(api.trainings);
  if (error !== null && options === null) return <p className="error-text">{error}</p>;
  if (options === null || trainings === null) return <p className="hint loading">Loading</p>;
  return <Form first={options} trainings={trainings} />;
}

function freeName(stage: string, reward: number, taken: string[]): string {
  for (let number = 1; ; number++) {
    const name = `stage${stage}-v${reward}-${number}`;
    if (!taken.includes(name)) return name;
  }
}

function Form({ first, trainings }: { first: TrainingOptions; trainings: TrainingView[] }) {
  const navigate = useNavigate();
  const [options, setOptions] = useState(first); // grows when a reward version is saved
  const taken = [...options.parent_models, ...trainings.map((entry) => entry.job.job_id)];
  const [stage, setStage] = useState("3");
  const chosenStage = options.stages.find((entry) => entry.id === stage) ?? options.stages[0]!;
  const [parent, setParent] = useState<string | null>(chosenStage.suggested_parent);
  const [version, setVersion] = useState(options.standard_reward);
  const [name, setName] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [settings, setSettings] = useState<Texts>({});
  const [scenarios, setScenarios] = useState(String(options.training_scenarios));
  const [refused, setRefused] = useState<{ field: string | null; text: string } | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [hasNewValues, setHasNewValues] = useState(false);

  const isHold = chosenStage.task === "hold";
  const id = name ?? freeName(stage, isHold ? 2 : version, taken);
  const scenarioLimits: Limits = { min: 1, max: options.training_scenarios, type: "integer" };
  const textOf = (setting: string, normal: number | null | undefined) => settings[setting] ?? String(normal ?? "");
  const mistakes = options.settings.some(
    (option) => mistakeIn(textOf(option.name, option.default), option) !== null,
  );
  const serverText = (field: string) => (refused?.field === field ? refused.text : null);
  const steps = Number(textOf("total_steps", null) || options.settings.find((o) => o.name === "total_steps")!.default);

  const start = async () => {
    setRefused(null);
    setIsSending(true);
    try {
      const changed = Object.entries(settings).map(([key, text]) => [key, Number(text)]);
      await api.startTraining({
        job_id: id,
        stage,
        parent_model: parent,
        seed: 0,
        note,
        reward_version: isHold ? null : version,
        first_scenario: 0,
        scenarios: Number(scenarios),
        settings: Object.fromEntries(changed) as Record<string, number>,
      });
      void navigate(`/train/trainings/${id}`);
    } catch (reason) {
      const field = reason instanceof ApiError ? reason.field : null;
      setRefused({ field, text: messageOf(reason) });
      setIsSending(false);
    }
  };
  const setting = (option: TrainingOptions["settings"][number]) => {
    const text = textOf(option.name, option.default);
    return (
      <Row
        key={option.name}
        label={option.label}
        help={option.help}
        mistake={mistakeIn(text, option) ?? serverText(`settings.${option.name}`)}
        isChanged={Number(text) !== option.default}
      >
        {(props) => (
          <input
            {...props}
            className="box text"
            inputMode="decimal"
            value={text}
            onChange={(event) => {
              setRefused(null);
              setSettings({ ...settings, [option.name]: event.target.value });
            }}
          />
        )}
      </Row>
    );
  };
  const inGroup = (group: string) => options.settings.filter((option) => option.group === group);
  const advancedHasMistake = inGroup("advanced").some(
    (o) =>
      mistakeIn(textOf(o.name, o.default), o) !== null || refused?.field === `settings.${o.name}`,
  );

  return (
    <form
      className="new-training"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void start();
      }}
    >
      <section className="panel details-part">
        <h3>What to learn</h3>
        <Row label="Stage" help={chosenStage.help} mistake={serverText("stage")}>
          {(props) => (
            <select
              {...props}
              value={stage}
              onChange={(event) => {
                setStage(event.target.value);
                const next = options.stages.find((entry) => entry.id === event.target.value);
                setParent(next?.suggested_parent ?? null);
              }}
            >
              {options.stages.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.id}, {entry.title}
                </option>
              ))}
            </select>
          )}
        </Row>
        <p className="hint">To pass this stage: {chosenStage.gate}.</p>
        <Row
          label="Starting model"
          help="The new pilot begins with everything this one can do. The starting model itself does not change."
          mistake={serverText("parent_model")}
        >
          {(props) => (
            <select
              {...props}
              value={parent ?? ""}
              onChange={(event) => setParent(event.target.value || null)}
            >
              <option value="">None, start from zero</option>
              {options.parent_models.map((entry) => (
                <option key={entry} value={entry}>
                  {entry}
                  {entry === chosenStage.suggested_parent ? " (suggested)" : ""}
                </option>
              ))}
            </select>
          )}
        </Row>
        <Row
          label="Training courses"
          help="From how many different random courses it learns. More is better: with few, it learns them by heart."
          mistake={mistakeIn(scenarios, scenarioLimits) ?? serverText("scenarios")}
        >
          {(props) => (
            <input
              {...props}
              className="box text"
              inputMode="numeric"
              value={scenarios}
              onChange={(event) => {
                setRefused(null);
                setScenarios(event.target.value);
              }}
            />
          )}
        </Row>
        <Row label="Name" help="Of the training and of the model that comes out." mistake={serverText("job_id")}>
          {(props) => (
            <input
              {...props}
              className="box text"
              value={id}
              onChange={(event) => {
                setRefused(null);
                setName(event.target.value);
              }}
            />
          )}
        </Row>
        <Row label="Note" help="What you want to find out. It helps you later." mistake={serverText("note")}>
          {(props) => (
            <input
              {...props}
              className="box text"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          )}
        </Row>
      </section>

      <section className="panel details-part">
        <h3>What earns points</h3>
        {isHold ? (
          <p>This stage always uses the hold reward, version 2.</p>
        ) : (
          <Reward
            options={options}
            version={version}
            mistake={serverText("reward_version")}
            onVersion={setVersion}
            onOptions={setOptions}
            onOpenValues={setHasNewValues}
          />
        )}
      </section>

      <section className="panel details-part">
        <h3>How to learn</h3>
        {inGroup("basic").map(setting)}
        <details className="fold" open={advancedHasMistake || undefined}>
          <summary>Advanced settings</summary>
          <p className="hint">The defaults have worked before. Change only one thing at a time.</p>
          {inGroup("advanced").map(setting)}
        </details>
      </section>

      <section className="panel details-part">
        <h3>Before you start</h3>
        <ul className="warnings">
          <li>A high reward in training is not proof. Evaluate the model afterwards.</li>
          <li>This makes a new model. No existing model changes.</li>
          <li>Live flying on Simulate and Play can be slower while it learns.</li>
        </ul>
        <p>
          {options.steps_per_second === null || !(steps > 0)
            ? "How long it takes is measured in the first minutes."
            : `About ${duration(steps / options.steps_per_second)}, at the speed of the last training here. After it, the last check takes some minutes.`}
        </p>
        {refused !== null && refused.field === null && <p className="error-text">{refused.text}</p>}
        {refused !== null && refused.field !== null && (
          <p className="error-text">Fix the marked field first.</p>
        )}
        {hasNewValues && <p className="warning-text">Save or drop the changed reward values first.</p>}
        <div className="buttons">
          <button
            type="submit"
            className="primary"
            disabled={isSending || mistakes || hasNewValues || mistakeIn(scenarios, scenarioLimits) !== null}
          >
            {isSending ? "Starting" : "Start training"}
          </button>
          <Link className="button" to="/train">
            Cancel
          </Link>
        </div>
      </section>
    </form>
  );
}

interface InputProps {
  id: string;
  "aria-invalid": boolean;
  "aria-describedby": string;
}

function Row(props: {
  label: string;
  help: string;
  mistake: string | null;
  isChanged?: boolean;
  children(input: InputProps): ReactNode;
}) {
  const id = useId();
  return (
    <div className="form-row">
      <label htmlFor={id}>
        {props.label}
        {props.isChanged && <small> changed</small>}
      </label>
      <div className={props.mistake === null ? "" : "has-mistake"}>
        {props.children({
          id,
          "aria-invalid": props.mistake !== null,
          "aria-describedby": `${id}-help`,
        })}
        <p id={`${id}-help`} className={props.mistake === null ? "hint" : "error-text"}>
          {props.mistake ?? props.help}
        </p>
      </div>
    </div>
  );
}

function Reward(props: {
  options: TrainingOptions;
  version: number;
  mistake: string | null;
  onVersion(version: number): void;
  onOptions(options: TrainingOptions): void;
  onOpenValues(isOpen: boolean): void;
}) {
  const { options, version, onVersion, onOptions, onOpenValues } = props;
  const reward = options.rewards.find((entry) => entry.version === version)!;
  const [draft, setDraft] = useState<Texts | null>(null);
  const [name, setName] = useState("");
  const [refused, setRefused] = useState<{ field: string | null; text: string } | null>(null);

  const open = (next: Texts | null) => {
    setDraft(next);
    setRefused(null);
    onOpenValues(next !== null);
  };
  const save = async () => {
    try {
      const values = Object.entries(draft ?? {}).map(([key, text]) => [key, Number(text)]);
      const saved = await api.saveReward({
        name,
        based_on: version,
        values: Object.fromEntries(values) as Record<string, number>,
      });
      onOptions({ ...options, rewards: [...options.rewards, saved] });
      onVersion(saved.version);
      setName("");
      open(null);
    } catch (reason) {
      const field = reason instanceof ApiError ? reason.field : null;
      setRefused({ field, text: messageOf(reason) });
    }
  };
  const mistake = (value: TrainingOptions["reward_values"][number]) =>
    draft === null
      ? null
      : (mistakeIn(draft[value.name] ?? "", value) ??
        (refused?.field === `values.${value.name}` ? refused.text : null));

  return (
    <>
      <Row label="Reward version" help={reward.help} mistake={props.mistake}>
        {(input) => (
          <select
            {...input}
            disabled={draft !== null}
            value={version}
            onChange={(event) => onVersion(Number(event.target.value))}
          >
            {options.rewards.map((entry) => (
              <option key={entry.version} value={entry.version}>
                {entry.version}, {entry.name}
                {entry.version === options.standard_reward ? " (judges all models)" : ""}
              </option>
            ))}
          </select>
        )}
      </Row>
      {!reward.honest_fuel && (
        <p className="warning-text">
          This version counts the fuel from the tanks, so the pilot can earn points by pumping the
          throttle.
        </p>
      )}
      {draft === null ? (
        <>
          <dl className="facts reward-values">
            {options.reward_values.map((value) => (
              <div key={value.name}>
                <dt title={value.help}>{value.label}</dt>
                <dd>{reward.values[value.name]}</dd>
              </div>
            ))}
          </dl>
          <button
            type="button"
            onClick={() =>
              open(Object.fromEntries(Object.entries(reward.values).map(([k, v]) => [k, String(v)])))
            }
          >
            Change the values
          </button>
        </>
      ) : (
        <>
          <p className="hint">
            Version {version} stays as it is. Your values become a new version with its own name.
          </p>
          {options.reward_values.map((value) => (
            <Row
              key={value.name}
              label={value.label}
              help={value.help}
              mistake={mistake(value)}
              isChanged={Number(draft[value.name]) !== reward.values[value.name]}
            >
              {(input) => (
                <input
                  {...input}
                  className="box text"
                  inputMode="decimal"
                  value={draft[value.name] ?? ""}
                  onChange={(event) => {
                    setRefused(null);
                    setDraft({ ...draft, [value.name]: event.target.value });
                  }}
                />
              )}
            </Row>
          ))}
          <Row
            label="Name of the new version"
            help="Letters, numbers, - and _, such as less-fuel."
            mistake={refused !== null && !refused.field?.startsWith("values.") ? refused.text : null}
          >
            {(input) => (
              <input
                {...input}
                className="box text"
                value={name}
                onChange={(event) => {
                  setRefused(null);
                  setName(event.target.value);
                }}
              />
            )}
          </Row>
          <div className="buttons">
            <button
              type="button"
              className="primary"
              disabled={name === "" || options.reward_values.some((value) => mistake(value) !== null)}
              onClick={() => void save()}
            >
              Save as a new version
            </button>
            <button type="button" onClick={() => open(null)}>
              Drop the changes
            </button>
          </div>
        </>
      )}
    </>
  );
}

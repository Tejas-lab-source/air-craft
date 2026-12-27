import { useEffect, useRef, useState } from "react";
import { ApiError, api, messageOf } from "../services/api";
import type { Comparison } from "../types";
import { count, day, pilotName, signed } from "./text";
import { useFetched } from "./useFetched";
import { WorkView, useWork } from "./WorkView";

const RULES = ["tuned_rules", "rules"];
const MOST = 6;
const SIZES = [20, 50, 100] as const;

export function Compare() {
  const { data: options } = useFetched(api.trainingOptions);
  const { data: comparisons, error: loadError, reload } = useFetched(api.comparisons);
  const [pilots, setPilots] = useState<string[]>(["tuned_rules"]);
  const [version, setVersion] = useState<number | null>(null);
  const [scenarios, setScenarios] = useState<(typeof SIZES)[number]>(100);
  const [error, setError] = useState<{ field: string | null; text: string } | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const work = useWork();
  const isComparing = work?.kind === "comparison";

  // The result is there when the work has gone.
  const wasComparing = useRef(false);
  useEffect(() => {
    if (wasComparing.current && !isComparing) void reload();
    wasComparing.current = isComparing;
  }, [isComparing, reload]);

  const start = async () => {
    setError(null);
    try {
      const reward_version = version ?? options!.standard_reward;
      const { name } = await api.startComparison({ pilots, reward_version, scenarios, stage: "3" });
      setChosen(name);
    } catch (reason) {
      const field = reason instanceof ApiError ? reason.field : null;
      setError({ field, text: messageOf(reason) });
    }
  };
  const toggle = (id: string) =>
    setPilots((old) => (old.includes(id) ? old.filter((entry) => entry !== id) : [...old, id]));
  const shown = comparisons?.find((entry) => entry.comparison_id === chosen) ?? comparisons?.[0];

  return (
    <div className="compare">
      <form
        className="panel details-part"
        onSubmit={(event) => {
          event.preventDefault();
          void start();
        }}
      >
        <h3>Choose two or more pilots</h3>
        <fieldset className="pilot-choice" disabled={isComparing}>
          {[...RULES, ...(options?.parent_models ?? [])].map((id) => (
            <label key={id} className="check">
              <input
                type="checkbox"
                checked={pilots.includes(id)}
                disabled={!pilots.includes(id) && pilots.length >= MOST}
                onChange={() => toggle(id)}
              />
              {pilotName(id)}
            </label>
          ))}
        </fieldset>
        <div className="field">
          <label htmlFor="compare-reward">Score everybody with reward version</label>
          <select
            id="compare-reward"
            value={version ?? options?.standard_reward ?? ""}
            onChange={(event) => setVersion(Number(event.target.value))}
          >
            {options?.rewards.map((reward) => (
              <option key={reward.version} value={reward.version}>
                {reward.version}, {reward.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <span className="field-label">Courses, the same for everybody</span>
          <div className="choice" role="group" aria-label="Courses">
            {SIZES.map((size) => (
              <button
                key={size}
                type="button"
                aria-pressed={scenarios === size}
                onClick={() => setScenarios(size)}
              >
                {size}
              </button>
            ))}
          </div>
          <p className="hint">Fewer are faster, but the result is less certain.</p>
        </div>
        {error !== null && <p className="error-text">{error.text}</p>}
        <button
          type="submit"
          className="primary"
          disabled={pilots.length < 2 || work !== null || options === null}
        >
          Compare
        </button>
        {isComparing && work && <WorkView work={work} />}
        {work !== null && !isComparing && (
          <p className="warning-text">The computer is working on {work.kind} {work.name}.</p>
        )}
        {comparisons !== null && comparisons.length > 1 && (
          <div className="field">
            <label htmlFor="compare-old">Earlier results</label>
            <select
              id="compare-old"
              value={shown?.comparison_id ?? ""}
              onChange={(event) => setChosen(event.target.value)}
            >
              {comparisons.map((entry) => (
                <option key={entry.comparison_id} value={entry.comparison_id}>
                  {day(entry.created)}: {entry.pilots.map((pilot) => pilotName(pilot.pilot)).join(", ")}
                </option>
              ))}
            </select>
          </div>
        )}
      </form>
      {loadError !== null && <p className="error-text">{loadError}</p>}
      {shown ? <Result comparison={shown} /> : <p className="hint">No comparison yet.</p>}
    </div>
  );
}

const ROWS: [title: string, value: (pilot: Comparison["pilots"][number]) => string][] = [
  ["Score, mean", (p) => p.score.toFixed(1)],
  ["Score, spread", (p) => p.spread.toFixed(1)],
  ["Score, worst flight", (p) => p.worst.toFixed(1)],
  ["Courses finished", (p) => `${(100 * p.completed).toFixed(0)}%`],
  ["Crashes", (p) => `${(100 * p.crash_rate).toFixed(0)}%`],
  ["Time", (p) => `${p.time_s.toFixed(0)} s`],
  ["Honest fuel", (p) => `${p.honest_fuel_kg.toFixed(0)} kg`],
  ["Fuel from the tanks", (p) => `${p.fuel_kg.toFixed(0)} kg`],
  ["Throttle flicker", (p) => p.throttle_travel.toFixed(3)],
];

export function Result({ comparison }: { comparison: Comparison }) {
  const { pilots, pairs, reference, scenarios, reward_version, created } = comparison;
  return (
    <section className="panel details-part" aria-label="Result of the comparison">
      <h3>
        {count(scenarios)} courses with wind, everybody scored with reward version {reward_version}
      </h3>
      <p className="hint">{day(created)}</p>
      <div className="table-scroll">
        <table className="models">
          <thead>
            <tr>
              <th />
              {pilots.map((pilot) => (
                <th key={pilot.pilot}>{pilotName(pilot.pilot)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ROWS.map(([title, value]) => (
              <tr key={title}>
                <th scope="row">{title}</th>
                {pilots.map((pilot) => (
                  <td key={pilot.pilot}>{value(pilot)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Better than the {pilotName(reference).toLowerCase()}?</h3>
      <p className="hint">
        The dot is the mean difference on the same courses. The line shows how sure that is: the truth
        lies inside it with 95% certainty. When it touches 0, the difference may be chance.
      </p>
      <Intervals pairs={pairs} />
      <ul className="answers">
        {pairs.map(({ pilot, difference, better_on }) => (
          <li key={pilot}>
            <b>{pilotName(pilot)}</b>: {answer(difference)} ({signed(difference.mean)}, from{" "}
            {signed(difference.low)} to {signed(difference.high)}). Better on {better_on} of {scenarios}{" "}
            courses.
          </li>
        ))}
      </ul>
    </section>
  );
}

export function answer({ low, high }: { low: number; high: number }): string {
  if (low > 0) return "really better";
  if (high < 0) return "really worse";
  return "no clear difference";
}

function Intervals({ pairs }: { pairs: Comparison["pairs"] }) {
  const reach = Math.max(1, ...pairs.flatMap(({ difference: d }) => [-d.low, d.high])) * 1.12;
  const x = (value: number) => 50 + (50 * value) / reach;
  return (
    <div className="intervals" aria-hidden="true">
      {pairs.map(({ pilot, difference: { mean, low, high } }) => (
        <div key={pilot}>
          <span>{pilotName(pilot)}</span>
          <div className="interval">
            <i className="interval-zero" />
            <i className="interval-line" style={{ left: `${x(low)}%`, width: `${x(high) - x(low)}%` }} />
            <i className="interval-dot" style={{ left: `${x(mean)}%` }} />
          </div>
        </div>
      ))}
      <div>
        <span />
        <p className="interval-axis">
          <span>worse, {signed(-reach, 1)}</span>
          <span>0</span>
          <span>better, {signed(reach, 1)}</span>
        </p>
      </div>
    </div>
  );
}

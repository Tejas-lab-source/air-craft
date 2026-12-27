import type { ProgressLine } from "../types";
import { LineChart, type Series } from "./Chart";
import { partName } from "./text";

/** All values with this name, of one kind of line. Rounds without a finished flight have none. */
function values(
  lines: ProgressLine[],
  type: ProgressLine["type"],
  read: (line: ProgressLine) => unknown,
): [number, number][] {
  return lines.flatMap((line) => {
    const value = line.type === type ? read(line) : undefined;
    return typeof value === "number" && Number.isFinite(value) ? [[line.steps, value]] : [];
  });
}

const PPO: [name: string, title: string, help: string][] = [
  ["approx_kl", "Change per update", "How much the behaviour changed. Usually below 0.03."],
  ["clip_fraction", "Limited changes", "Share of the corrections that were cut off as too large."],
  ["explained_variance", "Foresight", "How well it predicts its own points: 1 is perfect, 0 is useless."],
  ["value_loss", "Error of the prediction", "Should fall and then stay low."],
  ["policy_loss", "Policy loss", "Moves around 0. Its size says little."],
  ["entropy", "Entropy", "How much it still tries out. For this network it can be above 0."],
  ["action_spread", "Spread of the actions", "How far the tried actions lie apart. It should shrink."],
];

const percent = (value: number) => `${(100 * value).toFixed(0)}%`;

export function Curves({ lines }: { lines: ProgressLine[] }) {
  const one = (name: string, read: (line: ProgressLine) => unknown): Series[] => [
    { name, color: "one", points: values(lines, "update", read) },
  ];
  const both = (field: string): Series[] => [
    { name: "While learning", color: "one", points: values(lines, "update", (l) => l[field]) },
    {
      name: "Check flights",
      color: "two",
      hasDots: true,
      points: values(lines, "validation", (l) => l[field]),
    },
  ];
  const parts = [...new Set(lines.flatMap((line) => Object.keys(line.parts ?? {})))];
  const failed = values(lines, "validation", (l) => Number(l.failed_flights) / Number(l.flights));

  return (
    <>
      <section className="curves">
        <LineChart
          title="Reward per flight"
          help="Check flights use courses it does not train on, and no random tries."
          series={both("mean_reward")}
        />
        <LineChart
          title="Failed flights"
          help="Crashed, left the area or ran out of fuel."
          format={percent}
          series={[
            { name: "While learning", color: "one", points: values(lines, "update", (l) => l.crash_rate) },
            { name: "Check flights", color: "two", hasDots: true, points: failed },
          ]}
        />
        <LineChart
          title="Throttle flicker"
          help="How far the throttle moves in one second. The rules pilot needs about 0.006."
          series={both("throttle_travel")}
        />
      </section>
      <h3>Where the reward comes from</h3>
      <section className="curves curves-small">
        {parts.map((name) => (
          <LineChart
            key={name}
            title={partName(name)}
            series={one("Points per flight", (line) => line.parts?.[name])}
          />
        ))}
      </section>
      <details className="fold">
        <summary>How the learning itself goes (PPO values)</summary>
        <section className="curves curves-small">
          {PPO.map(([name, title, help]) => (
            <LineChart key={name} title={title} help={help} series={one(title, (l) => l[name])} />
          ))}
        </section>
      </details>
    </>
  );
}

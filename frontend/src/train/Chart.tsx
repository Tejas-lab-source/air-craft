// A line chart for one measure. Two measures with different units never share one: they get two
// charts. The numbers are also there as a table, for everybody who cannot see the lines.
import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";

export interface Series {
  name: string;
  /** The first two colours are checked for colour-blind readers. */
  color: "one" | "two";
  points: [steps: number, value: number][];
  /** Few single measurements get dots. */
  hasDots?: boolean;
}

interface Props {
  title: string;
  help?: string;
  series: Series[];
  format?: (value: number) => string;
}

const HEIGHT = 170;
const [LEFT, RIGHT, TOP, BOTTOM] = [54, 12, 10, 24];

const plain = (value: number) => {
  const size = Math.abs(value);
  if (size !== 0 && size < 0.01) return value.toExponential(1);
  return value.toLocaleString("en-US", { maximumFractionDigits: size < 10 ? 2 : size < 100 ? 1 : 0 });
};
const steps = (value: number) =>
  value >= 1e6 ? `${Number((value / 1e6).toFixed(2))} M` : value >= 1000 ? `${Math.round(value / 1000)} k` : String(Math.round(value));

/** Round numbers for the axis, such as 0, 20, 40. */
export function ticks(low: number, high: number, wanted = 4): number[] {
  if (high <= low) return [low];
  const rough = (high - low) / wanted;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((part) => part * power).find((entry) => entry >= rough)!;
  const list: number[] = [];
  for (let value = Math.ceil(low / step) * step; value <= high + step * 1e-6; value += step) {
    list.push(Number(value.toPrecision(12)));
  }
  return list;
}

export function LineChart({ title, help, series, format = plain }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(420);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => entry && setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  const scale = useMemo(() => {
    const all = series.flatMap((entry) => entry.points);
    if (all.length === 0) return null;
    const right = Math.max(...all.map(([x]) => x));
    const values = all.map(([, y]) => y);
    let [low, high] = [Math.min(...values), Math.max(...values)];
    const room = (high - low || Math.abs(high) || 1) * 0.08;
    // No room below zero for something that can never be negative.
    low = low >= 0 && low - room < 0 ? 0 : low - room;
    high += room;
    return {
      right, low, high,
      x: (value: number) => LEFT + (value / (right || 1)) * (width - LEFT - RIGHT),
      y: (value: number) => TOP + ((high - value) / (high - low)) * (HEIGHT - TOP - BOTTOM),
    };
  }, [series, width]);

  const point = (event: PointerEvent<SVGSVGElement>) => {
    if (!scale) return;
    const { left } = event.currentTarget.getBoundingClientRect();
    const part = (event.clientX - left - LEFT) / (width - LEFT - RIGHT);
    setAt(Math.min(1, Math.max(0, part)) * scale.right);
  };
  const near = (entry: Series) =>
    at === null
      ? null
      : entry.points.reduce<[number, number] | null>(
          (best, now) => (!best || Math.abs(now[0] - at) < Math.abs(best[0] - at) ? now : best),
          null,
        );

  return (
    <figure className="chart">
      <figcaption>
        <b>{title}</b>
        {series.length > 1 && (
          <span className="chart-names">
            {series.map((entry) => (
              <span key={entry.name} className={`line-${entry.color}`}>
                <i /> {entry.name}
              </span>
            ))}
          </span>
        )}
        {help && <small>{help}</small>}
      </figcaption>
      <div ref={box} className="chart-box">
        {scale === null ? (
          <p className="hint">Not measured in this training.</p>
        ) : (
          <svg
            width={width}
            height={HEIGHT}
            role="img"
            aria-label={`${title}, as a line over the training`}
            onPointerMove={point}
            onPointerLeave={() => setAt(null)}
          >
            {ticks(scale.low, scale.high).map((value) => (
              <g key={value}>
                <line x1={LEFT} x2={width - RIGHT} y1={scale.y(value)} y2={scale.y(value)} className="chart-grid" />
                <text x={LEFT - 7} y={scale.y(value) + 4} textAnchor="end">{format(value)}</text>
              </g>
            ))}
            {ticks(0, scale.right, Math.max(2, Math.floor(width / 110))).map((value) => (
              <text key={value} x={scale.x(value)} y={HEIGHT - 7} textAnchor="middle">{steps(value)}</text>
            ))}
            {series.map((entry) => (
              <g key={entry.name} className={`line-${entry.color}`}>
                <polyline points={entry.points.map(([x, y]) => `${scale.x(x)},${scale.y(y)}`).join(" ")} />
                {(entry.hasDots || entry.points.length === 1) &&
                  entry.points.map(([x, y]) => <circle key={x} cx={scale.x(x)} cy={scale.y(y)} r="4" />)}
              </g>
            ))}
            {at !== null && <line x1={scale.x(at)} x2={scale.x(at)} y1={TOP} y2={HEIGHT - BOTTOM} className="chart-cursor" />}
          </svg>
        )}
        {scale !== null && at !== null && (
          <div className="chart-tip" style={scale.x(at) > width / 2 ? { left: LEFT + 6 } : { right: RIGHT + 4 }}>
            {series.map((entry) => {
              const found = near(entry);
              return found && (
                <p key={entry.name} className={`line-${entry.color}`}>
                  <i /> {steps(found[0])}: <b>{format(found[1])}</b>
                </p>
              );
            })}
          </div>
        )}
      </div>
      {scale !== null && (
        <details className="chart-table">
          <summary>As a table</summary>
          <div>
            <table>
              <thead>
                <tr><th>Decisions</th><th>Measured in</th><th>Value</th></tr>
              </thead>
              <tbody>
                {series.flatMap((entry) =>
                  entry.points.map(([x, y]) => (
                    <tr key={`${entry.name}${x}`}><td>{steps(x)}</td><td>{entry.name}</td><td>{format(y)}</td></tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </figure>
  );
}

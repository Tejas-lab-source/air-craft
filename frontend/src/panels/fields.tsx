// Form fields. Each knows its path in the scenario, reads its value from the store, and shows the
// problems that the server reports for exactly that path.
import { useEffect, useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { getAt } from "../store/paths";
import { problems, useSetup } from "../store/setup";
import { useShallow } from "zustand/react/shallow";

function useProblems(path: string) {
  return useSetup(
    useShallow((state) =>
      problems(state)
        .filter((problem) => problem.field === path)
        .map((problem) => `${problem.kind}:${problem.message}`),
    ),
  );
}

/** Problems at a path that has no single field, such as "aircraft[1].start". */
export function Problems({ path, id }: { path: string; id?: string }) {
  const list = useProblems(path);
  if (list.length === 0) return null;
  return (
    <ul className="problems" id={id} role="status">
      {list.map((entry) => {
        const [kind, ...message] = entry.split(":");
        return (
          <li key={entry} className={`${kind}-text`}>
            {message.join(":")}
          </li>
        );
      })}
    </ul>
  );
}

const show = (value: number) => String(Number(value.toFixed(6)));

interface NumberBoxProps {
  label: string;
  unit?: string;
  step?: number;
  value: number;
  isWhole?: boolean;
  /** Where the problems of this box are listed. */
  path: string;
  onValue(value: number): void;
}

export function NumberBox(props: NumberBoxProps) {
  const { label, unit, step = 1, value, isWhole = false, path, onValue } = props;
  // What was typed, and the value it led to. When the value changes in another way, such as by
  // dragging on the map, the typed text is old and the value is shown again.
  const [draft, setDraft] = useState<{ text: string; value: number } | null>(null);
  const text = draft?.value === value ? draft.text : show(value);
  const setTyped = useSetup((state) => state.setTyped);
  const hasError = useProblems(path).some((entry) => entry.startsWith("error"));
  const id = useId();

  // A mistake is forgotten with its text: when the value changes, or when the field goes away.
  useEffect(() => () => setTyped(path, null), [value, path, setTyped]);

  const type = (typed: string) => {
    const number = typed.trim() === "" ? Number.NaN : Number(typed);
    let mistake: string | null = null;
    if (!Number.isFinite(number)) mistake = "Enter a number";
    else if (isWhole && (!Number.isInteger(number) || number < 0)) {
      mistake = "Enter a whole number, 0 or more";
    }
    setDraft({ text: typed, value: mistake === null ? number : value });
    setTyped(path, mistake);
    if (mistake === null) onValue(number);
  };

  const useArrows = (event: KeyboardEvent) => {
    const side = event.key === "ArrowUp" ? 1 : event.key === "ArrowDown" ? -1 : 0;
    if (side === 0) return;
    event.preventDefault();
    type(show(value + side * step));
  };

  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <span className={hasError ? "box box-error" : "box"}>
        <input
          id={id}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          value={text}
          aria-invalid={hasError}
          aria-describedby={`${id}-problems`}
          onChange={(event) => type(event.target.value)}
          onKeyDown={useArrows}
          onBlur={() => Number(text) === value && text.trim() !== "" && setDraft(null)}
        />
        {unit !== undefined && <small>{unit}</small>}
      </span>
      <Problems path={path} id={`${id}-problems`} />
    </div>
  );
}

interface FieldProps {
  path: string;
  label: string;
  unit?: string;
  step?: number;
}

export function NumberField({ path, ...rest }: FieldProps) {
  const value = useSetup((state) => state.scenario && getAt(state.scenario, path));
  const setValue = useSetup((state) => state.setValue);
  if (typeof value !== "number") return null;
  return <NumberBox {...rest} path={path} value={value} onValue={(v) => setValue(path, v)} />;
}

/** A radius that may have no limit, which the scenario writes as null. */
export function LimitField({ path, ...rest }: FieldProps) {
  const value = useSetup((state) => state.scenario && getAt(state.scenario, path));
  const setValue = useSetup((state) => state.setValue);
  return (
    <div className="limit">
      {typeof value === "number" ? (
        <NumberField path={path} {...rest} />
      ) : (
        <div className="field">
          <span className="field-label">{rest.label}</span>
          <span className="box box-off">no limit</span>
        </div>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={value === null}
          onChange={(event) => setValue(path, event.target.checked ? null : 150)}
        />
        {rest.label}: no limit
      </label>
    </div>
  );
}

export function CheckField({ path, label }: { path: string; label: string }) {
  const value = useSetup((state) => state.scenario && getAt(state.scenario, path));
  const setValue = useSetup((state) => state.setValue);
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={value === true}
        onChange={(event) => setValue(path, event.target.checked)}
      />
      {label}
    </label>
  );
}

export function Group({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <section className="group">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

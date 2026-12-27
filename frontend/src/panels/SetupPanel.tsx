import { useState, type KeyboardEvent } from "react";
import { useLive } from "../store/live";
import { useServer } from "../store/server";
import { errorsInside, isEdited, problems, useSetup, whyNotReady } from "../store/setup";
import type { AircraftId, Scenario } from "../types";
import { CheckField, Group, LimitField, NumberBox, NumberField, Problems } from "./fields";
import { PilotPicker } from "./PilotPicker";
import { RecordingList } from "./ReplayPanel";

type Tab = "race" | "A" | "B" | "area" | "replays";

const TABS: { id: Tab; name: string }[] = [
  { id: "race", name: "Race" },
  { id: "A", name: "Jet A" },
  { id: "B", name: "Jet B" },
  { id: "area", name: "Area" },
  { id: "replays", name: "Replays" },
];

/** Which parts of the scenario a tab shows. Its error count and the problem list use this. */
function pathsOf(tab: Tab, scenario: Scenario): string[] {
  if (tab === "race") return ["seed", "name"];
  if (tab === "replays") return [];
  if (tab === "area") return ["map", "environment", "time_limit_s", "task.capture_radius_m"];
  const jets = scenario.aircraft.flatMap((jet, i) => (jet.id === tab ? [`aircraft[${i}]`] : []));
  const ships = scenario.carriers.flatMap((carrier, i) =>
    carrier.supports === tab ? [`carriers[${i}]`] : [],
  );
  return [...jets, ...ships, `task.courses.${tab}`];
}

export function SetupPanel() {
  const [tab, setTab] = useState<Tab>("race");
  const scenario = useSetup((state) => state.scenario);
  const loads = useSetup((state) => state.loads);
  const loadError = useSetup((state) => state.loadError);
  const isLocked = useLive((state) => state.scenario !== null);
  const isOffline = useServer((state) => state.state === "offline");

  if (scenario === null) {
    return (
      <section className="panel setup" aria-label="Setup">
        <h2>Setup</h2>
        {loadError === null ? (
          <p className="hint loading">
            {isOffline ? "Waiting for the server" : "Loading scenarios"}
          </p>
        ) : (
          <p className="error-text">{loadError} The page tries again by itself.</p>
        )}
      </section>
    );
  }
  return (
    <section className="panel setup" aria-label="Setup">
      <header>
        <h2>Setup</h2>
        {isLocked && <span className="badge">Locked: this race uses these values</span>}
      </header>
      <div className="tabs" role="tablist" onKeyDown={moveTab}>
        {TABS.map(({ id, name }) => (
          <TabButton key={id} tab={id} name={name} isOpen={tab === id} onOpen={() => setTab(id)} />
        ))}
      </div>
      {/* The key forgets half-typed text when another scenario is loaded. */}
      <fieldset key={loads} disabled={isLocked} className="setup-body">
        {tab === "race" && <RaceTab />}
        {tab === "area" && <AreaTab />}
        {tab === "replays" && <RecordingList />}
        {(tab === "A" || tab === "B") && <JetTab key={tab} id={tab} scenario={scenario} />}
      </fieldset>
      {!isLocked && <ProblemList scenario={scenario} onOpen={setTab} />}
      {!isLocked && <SaveBar />}
    </section>
  );
}

/** The arrow keys open the tab beside this one, as in other programs. */
function moveTab(event: KeyboardEvent<HTMLElement>): void {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (step === undefined) return;
  const tabs = [...event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]')];
  const next = tabs.at((tabs.indexOf(event.target as HTMLElement) + step) % tabs.length);
  next?.focus();
  next?.click();
}

function TabButton(props: { tab: Tab; name: string; isOpen: boolean; onOpen(): void }) {
  const count = useSetup((state) =>
    state.scenario ? errorsInside(state, pathsOf(props.tab, state.scenario)) : 0,
  );
  return (
    <button
      type="button"
      role="tab"
      aria-selected={props.isOpen}
      tabIndex={props.isOpen ? 0 : -1}
      className={`tab tab-${props.tab}`}
      onClick={props.onOpen}
    >
      {props.name}{" "}
      {count > 0 && (
        <b className="count" aria-label={`${count} to fix`}>
          {count}
        </b>
      )}
    </button>
  );
}

function RaceTab() {
  const { scenarios, baseId, scenario, seed, loadError } = useSetup();
  const loadScenario = useSetup((state) => state.loadScenario);
  const setValue = useSetup((state) => state.setValue);
  const option = (entry: { id: string; name: string }) => (
    <option key={entry.id} value={entry.id}>
      {entry.name}
    </option>
  );
  const saved = scenarios?.filter((entry) => !entry.read_only) ?? [];
  return (
    <>
      <Group title="Scenario">
        <div className="field">
          <label htmlFor="preset">Preset</label>
          <select
            id="preset"
            value={baseId ?? ""}
            onChange={(event) => void loadScenario(event.target.value)}
          >
            <optgroup label="Presets">
              {scenarios?.filter((entry) => entry.read_only).map(option)}
            </optgroup>
            {saved.length > 0 && <optgroup label="Saved by you">{saved.map(option)}</optgroup>}
          </select>
        </div>
        {loadError !== null && <p className="error-text">{loadError}</p>}
        <div className="field">
          <label htmlFor="name">Name</label>
          <input
            id="name"
            className="box text"
            value={scenario?.name ?? ""}
            onChange={(event) => setValue("name", event.target.value)}
          />
          <Problems path="name" />
        </div>
        <NumberBox
          label="Seed"
          path="seed"
          value={seed}
          isWhole
          onValue={(value) => useSetup.setState({ seed: value })}
        />
        <p className="hint">The same seed gives the same sensor errors again.</p>
      </Group>
      <PilotPicker />
    </>
  );
}

function AreaTab() {
  return (
    <>
      <Group title="Battle area">
        <div className="pair">
          <NumberField path="map.width_km" label="Width" unit="km" step={10} />
          <NumberField path="map.height_km" label="Height" unit="km" step={10} />
          <NumberField path="map.center.lat" label="Centre latitude" unit="°" step={0.1} />
          <NumberField path="map.center.lon" label="Centre longitude" unit="°" step={0.1} />
        </div>
        <Problems path="map" />
        <p className="hint">On the map, drag a corner. The centre stays where it is.</p>
      </Group>
      <Group title="Wind">
        <div className="pair">
          <NumberField path="environment.wind_mps" label="Speed" unit="m/s" />
          <NumberField path="environment.wind_from_deg" label="Blows from" unit="°" step={10} />
        </div>
      </Group>
      <Group title="Rules">
        <div className="pair">
          <NumberField path="time_limit_s" label="Time limit" unit="s" step={60} />
          <NumberField path="task.capture_radius_m" label="Waypoint radius" unit="m" step={100} />
        </div>
      </Group>
    </>
  );
}

function JetTab({ id, scenario }: { id: AircraftId; scenario: Scenario }) {
  const change = useSetup((state) => state.change);
  const index = scenario.aircraft.findIndex((jet) => jet.id === id);
  const jet = scenario.aircraft[index];
  if (!jet) return <p className="hint">This scenario has no jet {id}.</p>;
  const path = `aircraft[${index}]`;
  const course = scenario.task.courses[id] ?? [];
  const ship = scenario.carriers.findIndex((carrier) => carrier.supports === id);

  const setCourse = (next: typeof course) =>
    change((old) => ({
      ...old,
      task: { ...old.task, courses: { ...old.task.courses, [id]: next } },
    }));
  const addShip = () =>
    change((old) => {
      const used = new Set(old.carriers.map((carrier) => carrier.id));
      const name = ["C1", "C2", "C3"].find((entry) => !used.has(entry)) ?? "C4";
      const at = { lat: jet.start.lat, lon: jet.start.lon };
      const carrier = { id: name, label: "Radar support ship", supports: id, ...at };
      const limits = { radar_km: 150, datalink_km: 200 };
      return { ...old, carriers: [...old.carriers, { ...carrier, ...limits }] };
    });

  return (
    <>
      <Group title={jet.label}>
        <div className="pair">
          <NumberField path={`${path}.start.lat`} label="Latitude" unit="°" step={0.1} />
          <NumberField path={`${path}.start.lon`} label="Longitude" unit="°" step={0.1} />
          <NumberField path={`${path}.start.alt_m`} label="Height" unit="m" step={100} />
          <NumberField path={`${path}.start.heading_deg`} label="Heading" unit="°" step={5} />
          <NumberField path={`${path}.start.speed_mps`} label="Speed" unit="m/s" step={5} />
          <NumberField path={`${path}.fuel_kg`} label="Fuel" unit="kg" step={100} />
        </div>
        <Problems path={`${path}.start`} />
        <Problems path={path} />
      </Group>
      <Group title="Radar">
        <div className="pair">
          <NumberField path={`${path}.radar.range_km`} label="Radar range" unit="km" step={10} />
          <NumberField path={`${path}.radar.fov_deg`} label="Field of view" unit="°" step={10} />
        </div>
        <CheckField path={`${path}.radar.jammed`} label="Jammed: half range and larger errors" />
      </Group>
      <Group title="Radar support ship">
        {ship === -1 ? (
          <button type="button" onClick={addShip}>
            Add a ship
          </button>
        ) : (
          <>
            <div className="pair">
              <NumberField path={`carriers[${ship}].lat`} label="Ship latitude" unit="°" step={0.1} />
              <NumberField path={`carriers[${ship}].lon`} label="Ship longitude" unit="°" step={0.1} />
              <LimitField path={`carriers[${ship}].radar_km`} label="Ship radar" unit="km" step={10} />
              <LimitField path={`carriers[${ship}].datalink_km`} label="Data link" unit="km" step={10} />
            </div>
            <Problems path={`carriers[${ship}]`} />
            <button
              type="button"
              onClick={() =>
                change((old) => ({ ...old, carriers: old.carriers.filter((_, i) => i !== ship) }))
              }
            >
              Remove the ship
            </button>
          </>
        )}
      </Group>
      <Group title="Waypoints">
        <Problems path={`task.courses.${id}`} />
        {course.map((_, i) => {
          const at = `task.courses.${id}[${i}]`;
          return (
            <div key={i} className="waypoint">
              <b>{i + 1}</b>
              <NumberField path={`${at}.lat`} label={`Waypoint ${i + 1} latitude`} step={0.1} />
              <NumberField path={`${at}.lon`} label={`Waypoint ${i + 1} longitude`} step={0.1} />
              <NumberField path={`${at}.alt_m`} label={`Waypoint ${i + 1} height`} unit="m" step={100} />
              <button
                type="button"
                className="icon"
                aria-label={`Remove waypoint ${i + 1}`}
                disabled={course.length === 1}
                onClick={() => setCourse(course.filter((_entry, k) => k !== i))}
              >
                ×
              </button>
              <Problems path={at} />
            </div>
          );
        })}
        <button
          type="button"
          onClick={() => {
            const last = course.at(-1) ?? { ...jet.start };
            // Towards the centre, so that the new one is inside the battle area.
            const side = last.lat < scenario.map.center.lat ? 0.2 : -0.2;
            const lat = Number((last.lat + side).toFixed(4));
            setCourse([...course, { lat, lon: last.lon, alt_m: last.alt_m }]);
          }}
        >
          Add a waypoint
        </button>
      </Group>
    </>
  );
}

/** Every problem once, so that none can hide in a tab that is closed. */
function ProblemList({ scenario, onOpen }: { scenario: Scenario; onOpen(tab: Tab): void }) {
  const typed = useSetup((state) => state.typed);
  const report = useSetup((state) => state.report);
  const list = problems({ typed, report });
  if (list.length === 0) return null;
  const tabOf = (field: string) =>
    TABS.find(({ id }) =>
      pathsOf(id, scenario).some((path) => field === path || field.startsWith(path)),
    );
  const errors = list.filter((problem) => problem.kind === "error").length;
  const words = [
    errors > 0 ? `${errors} to fix` : null,
    list.length > errors ? `${list.length - errors} to know` : null,
  ];
  return (
    <details className="problem-list" open={errors > 0}>
      <summary>{words.filter((word) => word !== null).join(", ")}</summary>
      <ul>
        {list.map((problem) => {
          const tab = tabOf(problem.field);
          return (
            <li key={`${problem.field}${problem.message}`}>
              <button
                type="button"
                className={`link ${problem.kind}-text`}
                onClick={() => tab && onOpen(tab.id)}
              >
                {tab ? `${tab.name}: ` : ""}
                {problem.message}
              </button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function SaveBar() {
  const state = useSetup();
  const edited = isEdited(state);
  const problem = whyNotReady(state);
  return (
    <footer className="save-bar">
      <button
        type="button"
        disabled={!edited || problem !== null || state.busy !== null}
        onClick={() => void state.save()}
      >
        {state.busy === "saving" ? "Saving" : "Save as new"}
      </button>
      {state.notice !== null ? (
        <span className={`${state.notice.kind}-text`} role="status">
          {state.notice.text}
        </span>
      ) : (
        <span className="hint">
          {edited ? "Edited. Starting also saves it." : "Unchanged from the saved scenario"}
        </span>
      )}
    </footer>
  );
}

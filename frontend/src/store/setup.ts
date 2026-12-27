// The race that the user prepares. The form, the map and the start button all read it from here.
import { create } from "zustand";
import { api, messageOf } from "../services/api";
import type {
  AircraftId,
  ModelView,
  ProblemView,
  RunRequest,
  Scenario,
  ScenarioInfo,
  ScenarioReport,
} from "../types";
import { isInside, setAt } from "./paths";

const FIRST_PRESET = "preset_4";
const CHECK_AFTER_MS = 250;

/** "rules", or "model:" and the name of a trained model. */
export type PilotKey = string;

export interface SetupState {
  scenarios: ScenarioInfo[] | null;
  models: ModelView[] | null;
  loadError: string | null;
  /** The scenario on the server from which the edited one started. */
  baseId: string | null;
  base: Scenario | null;
  scenario: Scenario | null;
  /** Counts loaded scenarios, so that the form forgets half-typed text and the map moves there. */
  loads: number;
  /** Text that is not a number never reaches the scenario. Its message is kept here, by path. */
  typed: Record<string, string>;
  report: ScenarioReport | null;
  /** The scenario to which the report belongs. */
  checked: Scenario | null;
  checkError: string | null;
  pilots: Record<AircraftId, PilotKey>;
  seed: number;
  speed: number;
  busy: "saving" | "starting" | null;
  notice: { kind: "ok" | "error"; text: string } | null;

  loadLists(): Promise<void>;
  loadScenario(id: string): Promise<void>;
  /** Fill the form with the values of a run that was started earlier. */
  showRun(request: RunRequest): Promise<void>;
  setValue(path: string, value: unknown): void;
  change(edit: (scenario: Scenario) => Scenario): void;
  setTyped(path: string, message: string | null): void;
  check(): Promise<void>;
  save(): Promise<string | null>;
  /** The request for the server, or null when something is wrong. It saves an edited scenario. */
  prepareRun(): Promise<RunRequest | null>;
}

let timer: ReturnType<typeof setTimeout> | undefined;
let newestLoad = 0;

export const useSetup = create<SetupState>()((set, get) => ({
  scenarios: null,
  models: null,
  loadError: null,
  baseId: null,
  base: null,
  scenario: null,
  loads: 0,
  typed: {},
  report: null,
  checked: null,
  checkError: null,
  pilots: { A: "rules", B: "rules" },
  seed: 42,
  speed: 1,
  busy: null,
  notice: null,

  async loadLists() {
    try {
      const [scenarios, models] = await Promise.all([api.scenarios(), api.models()]);
      set({ scenarios, models, loadError: null });
      if (get().scenario === null) await get().loadScenario(FIRST_PRESET);
      else await get().check();
    } catch (error) {
      set({ loadError: messageOf(error) });
    }
  },

  async loadScenario(id) {
    newestLoad += 1;
    const load = newestLoad;
    try {
      const { scenario } = await api.scenario(id);
      if (load !== newestLoad) return; // the user has chosen another one meanwhile
      set((state) => ({
        baseId: id,
        base: scenario,
        scenario,
        loads: state.loads + 1,
        typed: {},
        report: null,
        checked: null,
        loadError: null,
        notice: null,
      }));
      await get().check();
    } catch (error) {
      if (load === newestLoad) set({ loadError: messageOf(error) });
    }
  },

  async showRun({ scenario_id, seed, speed, pilots }) {
    const keyOf = (id: AircraftId): PilotKey => {
      const pilot = pilots[id];
      return pilot?.type === "model" ? `model:${pilot.model_id}` : "rules";
    };
    set({ seed, speed, pilots: { A: keyOf("A"), B: keyOf("B") } });
    await get().loadScenario(scenario_id);
  },

  setValue(path, value) {
    get().change((scenario) => setAt(scenario, path, value));
  },

  change(edit) {
    const { scenario } = get();
    if (scenario === null) return;
    set({ scenario: edit(scenario), notice: null });
    clearTimeout(timer);
    timer = setTimeout(() => void get().check(), CHECK_AFTER_MS);
  },

  setTyped(path, message) {
    if ((get().typed[path] ?? null) === message) return;
    set((state) => {
      const { [path]: _, ...typed } = state.typed;
      return { typed: message === null ? typed : { ...typed, [path]: message } };
    });
  },

  async check() {
    const { scenario } = get();
    if (scenario === null) return;
    try {
      const report = await api.validate(scenario);
      // A slow answer about an older version must not replace a newer one.
      if (get().scenario === scenario) set({ report, checked: scenario, checkError: null });
    } catch (error) {
      if (get().scenario === scenario) set({ checkError: messageOf(error) });
    }
  },

  async save() {
    const { scenario, base } = get();
    if (scenario === null) return null;
    set({ busy: "saving", notice: null });
    // The presets stay as they are, so an edited one gets its own name.
    const name = isPreset(get()) && scenario.name === base?.name ? `${base.name} (edited)` : null;
    const saved = name === null ? scenario : { ...scenario, name };
    try {
      const { id } = await api.save(saved);
      set({
        baseId: id,
        base: saved,
        scenario: saved,
        checked: saved,
        notice: { kind: "ok", text: `Saved as "${saved.name}"` },
      });
      set({ scenarios: await api.scenarios() });
      return id;
    } catch (error) {
      set({ notice: { kind: "error", text: messageOf(error) } });
      return null;
    } finally {
      set({ busy: null });
    }
  },

  async prepareRun() {
    const id = isEdited(get()) ? await get().save() : get().baseId;
    const { scenario, pilots, seed, speed } = get();
    if (id === null || scenario === null) return null;
    const request: RunRequest = { scenario_id: id, seed, speed, pilots: {} };
    for (const jet of scenario.aircraft) {
      const key = pilots[jet.id];
      request.pilots[jet.id] = key.startsWith("model:")
        ? { type: "model", model_id: key.slice("model:".length) }
        : { type: "rules" };
    }
    return request;
  },
}));

function isPreset(state: SetupState): boolean {
  return state.scenarios?.find((entry) => entry.id === state.baseId)?.read_only ?? true;
}

export function isEdited(state: Pick<SetupState, "base" | "scenario">): boolean {
  return state.scenario !== state.base && !same(state.scenario, state.base);
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export interface Problem extends ProblemView {
  kind: "error" | "warning";
}

/** All problems, the user's typing mistakes first. */
export function problems(state: Pick<SetupState, "typed" | "report">): Problem[] {
  const typed = Object.entries(state.typed).map(([field, message]) => ({ field, message }));
  const kind = (list: readonly ProblemView[], name: Problem["kind"]) =>
    list.map((problem): Problem => ({ ...problem, kind: name }));
  return [
    ...kind(typed, "error"),
    ...kind(state.report?.errors ?? [], "error"),
    ...kind(state.report?.warnings ?? [], "warning"),
  ];
}

export function errorsInside(state: SetupState, paths: readonly string[]): number {
  return problems(state).filter(
    (problem) => problem.kind === "error" && paths.some((path) => isInside(problem.field, path)),
  ).length;
}

/** Why the race cannot start now, or null when it can. */
export function whyNotReady(state: SetupState): string | null {
  if (state.scenario === null) return "Loading";
  if (Object.keys(state.typed).length > 0) return "Fix the marked values first";
  if (state.checkError !== null) return state.checkError;
  if (state.checked !== state.scenario) return "Checking the values";
  if (state.report !== null && !state.report.valid) return "Fix the marked values first";
  return null;
}


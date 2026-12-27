// The run that is shown now: one store for the map, the panels and later the 3D view, so that they
// can never disagree. It only keeps what the server sends.
import { create } from "zustand";
import { ApiError, api, messageOf } from "../services/api";
import { LiveConnection } from "../services/live";
import type {
  Command,
  RunEvent,
  RunState,
  RunStatus,
  RunView,
  Scenario,
  Snapshot,
  SpectatorMessage,
} from "../types";
import { Frames } from "./frames";
import { newLegs, updateLegs, type Legs } from "./fuel";
import { useSetup } from "./setup";

const REMEMBERED_RUN = "air-craft.run";
const ENDED: readonly RunState[] = ["finished", "stopped", "failed"];

export type Connection = "none" | "connecting" | "open" | "reconnecting" | "ended" | "gone";

export interface LiveState {
  connection: Connection;
  run: RunView | null;
  scenario: Scenario | null;
  status: RunStatus | null;
  events: RunEvent[];
  legs: Legs;
  /** The newest snapshot. It changes 30 times a second, so panels read it through useLatest. */
  latest: Snapshot | null;
  frames: Frames;
  /** The server's answer to a command that it refused, or another problem with this run. */
  error: string | null;

  /** Show a run. The scenario is loaded when the page does not know it yet. */
  watch(run: RunView, scenario?: Scenario): Promise<void>;
  /** Look for the run that this browser watched last, for example after a reload. */
  resume(): Promise<void>;
  send(command: Command): void;
  /** Back to the setup. The run itself is not touched. */
  leave(): void;
}

const EMPTY = {
  connection: "none",
  run: null,
  scenario: null,
  status: null,
  events: [],
  legs: { A: [], B: [] },
  latest: null,
  error: null,
} satisfies Partial<LiveState>;

let connection: LiveConnection | null = null;

export const useLive = create<LiveState>()((set, get) => {
  let isFresh = true; // no snapshot since the connection was opened

  function onOpen(): void {
    isFresh = true;
    get().frames.breakTrail();
    set({ connection: "open", events: [] }); // the server repeats all events
  }

  function onMessage(message: SpectatorMessage): void {
    if (!("type" in message)) {
      set({ error: message.message });
      return;
    }
    if (message.type === "event") {
      set((state) => ({ events: [...state.events, message] }));
    } else if (message.type === "status") {
      set({ status: message });
      if (ENDED.includes(message.state)) void finish();
    } else {
      const last = isFresh ? null : get().latest;
      isFresh = false;
      get().frames.add(message, performance.now());
      set((state) => ({ latest: message, legs: updateLegs(state.legs, last, message) }));
    }
  }

  /** The run is over: fetch the exact result. */
  async function finish(): Promise<void> {
    connection?.close();
    connection = null;
    localStorage.removeItem(REMEMBERED_RUN);
    set({ connection: "ended" });
    const id = get().run?.run_id;
    if (id === undefined) return;
    try {
      const run = await api.run(id);
      if (get().run?.run_id === id) set({ run, error: run.error });
    } catch (error) {
      set({ error: `The result could not be loaded: ${messageOf(error)}` });
    }
  }

  return {
    ...EMPTY,
    frames: new Frames(),

    async watch(run, known) {
      const scenario = known ?? (await api.scenario(run.request.scenario_id)).scenario;
      get().leave(); // after waiting, so that two calls cannot leave two connections open
      localStorage.setItem(REMEMBERED_RUN, run.run_id);
      set({ connection: "connecting", run, scenario, legs: newLegs(scenario) });
      connection = new LiveConnection(run.run_id, {
        onOpen,
        onMessage,
        onLost: () => set({ connection: "reconnecting" }),
        onUnknownRun: () => {
          localStorage.removeItem(REMEMBERED_RUN);
          set({ connection: "gone", error: "The server was restarted, so this run is over" });
        },
      });
    },

    async resume() {
      const id = localStorage.getItem(REMEMBERED_RUN);
      if (id === null || get().connection !== "none") return;
      try {
        const run = await api.run(id);
        if (get().connection !== "none") return;
        if (ENDED.includes(run.state)) localStorage.removeItem(REMEMBERED_RUN);
        else {
          await get().watch(run);
          await useSetup.getState().showRun(run.request);
        }
      } catch (error) {
        // Without any answer, the run may still be there. It is asked again later.
        if (error instanceof ApiError) localStorage.removeItem(REMEMBERED_RUN);
      }
    },

    send(command) {
      set({ error: null });
      connection?.send(command);
    },

    leave() {
      connection?.close();
      connection = null;
      localStorage.removeItem(REMEMBERED_RUN);
      set({ ...EMPTY, frames: new Frames() });
    },
  };
});

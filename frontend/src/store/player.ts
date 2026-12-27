// The player's half of page 3. It knows the own jet and the own contacts, because the server sends
// nothing else to a player. It never imports the spectator's store: a test checks this.
import { create } from "zustand";
import { ApiError, api, messageOf } from "../services/api";
import { LiveConnection, stopRun } from "../services/live";
import { RACE_KEY, endLeftoverRace } from "../services/race";
import { DelayMeter } from "../play/delay";
import { Keys, type Assist } from "../play/keys";
import { findGamepad, readStick, type Stick } from "../play/stick";
import type {
  AircraftId,
  PlayerEvent,
  PlayerMessage,
  PlayerSnapshot,
  RunView,
  Scenario,
  Snapshot,
} from "../types";
import { Frames, PLAYER_DELAY_MS } from "./frames";
import { Clock, NO_TRAILS, stateAtStart, type Moment } from "./moment";

const SEND_EVERY_MS = 50;
const COUNT_FROM = 3;
const READY_WITHIN_MS = 60_000;

export type Phase = "choose" | "preparing" | "countdown" | "racing" | "paused" | "result";

export interface Choice {
  scenarioId: string;
  jet: AircraftId;
  /** "rules", or "model:" and the name of a trained model. */
  opponent: string;
  mode: "assisted" | "direct";
  /** Of the gamepad's sticks, 0 to 0.4. */
  deadZone: number;
}

interface PlayerState {
  phase: Phase;
  choice: Choice;
  count: number;
  /** Why the race stands still, or null. */
  pauseReason: string | null;
  isLost: boolean;
  error: string | null;
  run: RunView | null;
  /** Only the player's own part of it. */
  scenario: Scenario | null;
  events: PlayerEvent[];

  start(): Promise<void>;
  restart(): Promise<void>;
  /** Release every key and stop the clock of the race. */
  pause(reason: string): void;
  resume(): void;
  /** End the race now and show the result. */
  finish(): void;
  /** Back to the start screen. A race that goes on is ended, because nobody flies it any more. */
  quit(): Promise<void>;
  press(code: string, at: number): void;
  release(code: string): void;
}

/** What a player may know of a scenario: the own jet, the own course and the own ship. */
export function ownPart(scenario: Scenario, jet: AircraftId): Scenario {
  const { task } = scenario;
  return {
    ...scenario,
    aircraft: scenario.aircraft.filter((entry) => entry.id === jet),
    carriers: scenario.carriers.filter((entry) => entry.supports === jet),
    task: { ...task, courses: { [jet]: task.courses[jet] ?? [] } },
  };
}

/** The player's message in the shape that the 3D view draws, with one jet in it. */
function toSnapshot({ seq, sim_time_s, own, contacts }: PlayerSnapshot): Snapshot {
  return {
    type: "state",
    version: 1,
    seq,
    sim_time_s,
    aircraft: [{ ...own, contacts, mass_kg: 0 }],
  };
}

// What changes many times a second stays outside React.
let frames = new Frames(PLAYER_DELAY_MS);
let keys = new Keys(250);
let connection: LiveConnection<PlayerMessage> | null = null;
let sender: ReturnType<typeof setInterval> | undefined;
let inputSeq = 0;
let throttle = 0;
let sentAt = 0;
let turn = 0; // counts starts and ends, so that an old answer cannot disturb a new race
let begun = false;
let seed = 0;
let atStart: Moment | null = null;

export const delayMeter = new DelayMeter();

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export const usePlayer = create<PlayerState>()((set, get) => {
  /** Tell the server what the player wants now. It hears this 20 times a second. */
  function sendInput(): void {
    const { phase, choice } = get();
    if (connection === null || phase !== "racing") return;
    const now = performance.now();
    const passed_s = Math.min(0.2, (now - sentAt) / 1000);
    sentAt = now;
    if (choice.mode === "assisted") {
      sendCommand(keys.assist(passed_s));
      return;
    }
    const pad = findGamepad();
    if (pad === null) {
      get().pause("The gamepad is not connected any more.");
      return;
    }
    const stick = readStick(pad, choice.deadZone, throttle, passed_s);
    throttle = stick.throttle;
    sendCommand(stick);
  }

  function sendCommand(input: Assist | Stick): void {
    inputSeq += 1;
    const head = { aircraft: get().choice.jet, input_seq: inputSeq };
    if ("bank_deg" in input) connection?.send({ type: "assist", ...head, ...input });
    else connection?.send({ type: "control", ...head, ...input });
  }

  function onMessage(message: PlayerMessage): void {
    if (!("type" in message)) {
      set({ error: message.message });
      return;
    }
    if (message.type === "player_state") {
      if (frames.sample(Infinity) === null) throttle = message.own.throttle;
      frames.add(toSnapshot(message), performance.now());
    } else if (message.type === "event") {
      set((state) => ({ events: [...state.events, message] }));
    } else if (["finished", "stopped", "failed"].includes(message.state)) {
      void showResult();
    }
  }

  async function showResult(): Promise<void> {
    const now = turn;
    disconnect();
    const id = get().run?.run_id;
    if (id === undefined) return;
    try {
      const run = await api.run(id);
      if (turn === now) set({ run, phase: "result", error: run.error });
    } catch (error) {
      if (turn === now) set({ phase: "result", error: messageOf(error) });
    }
  }

  function connect(): void {
    const { run, choice } = get();
    if (run === null) return;
    const now = turn;
    connection = new LiveConnection<PlayerMessage>(
      run.run_id,
      `view=player&aircraft=${choice.jet}`,
      {
        onOpen: () => {
          set({ isLost: false, events: [] }); // the server repeats all events
          sentAt = performance.now();
          // The server lets a race go on when its player comes back. But a pause stays a pause.
          if (get().phase === "racing") sendInput();
          else connection?.send({ type: "pause" });
        },
        onMessage: (message) => turn === now && onMessage(message),
        onLost: () => {
          keys.releaseAll();
          set({ isLost: true });
        },
        onUnknownRun: () => set({ phase: "choose", error: "The server was restarted." }),
      },
    );
    sender = setInterval(sendInput, SEND_EVERY_MS);
  }

  function disconnect(): void {
    clearInterval(sender);
    connection?.close();
    connection = null;
  }

  /** 3, 2, 1, and then the race begins or goes on. */
  async function countDown(): Promise<void> {
    const now = turn;
    for (let count = COUNT_FROM; count > 0; count--) {
      set({ phase: "countdown", count, pauseReason: null });
      await wait(1000);
      if (turn !== now || get().phase !== "countdown") return;
    }
    set({ phase: "racing" });
    sentAt = performance.now();
    if (begun) connection?.send({ type: "resume" });
    else {
      begun = true;
      connect(); // the server starts the race when its player arrives
    }
  }

  /** The run needs a moment to start, and longer with a trained model. */
  async function untilReady(id: string): Promise<RunView> {
    const until = performance.now() + READY_WITHIN_MS;
    for (;;) {
      const run = await api.run(id);
      if (run.state === "waiting_for_player") return run;
      if (run.state !== "starting" || performance.now() > until) {
        throw new Error(run.error ?? "The race could not be started");
      }
      await wait(150);
    }
  }

  async function begin(): Promise<void> {
    turn += 1;
    const now = turn;
    disconnect();
    const { choice } = get();
    set({
      phase: "preparing", error: null, pauseReason: null, isLost: false, run: null, events: [],
    });
    try {
      const { scenario } = await api.scenario(choice.scenarioId);
      const own = ownPart(scenario, choice.jet);
      const other = choice.jet === "A" ? "B" : "A";
      const model_id = /^model:(.+)$/.exec(choice.opponent)?.[1];
      await endLeftoverRace();
      const run = await api.startRun({
        scenario_id: choice.scenarioId,
        seed,
        speed: 1,
        pilots: {
          [choice.jet]: { type: "human" },
          [other]: model_id === undefined ? { type: "rules" } : { type: "model", model_id },
        },
      });
      if (turn !== now) return await stopRun(run.run_id);
      localStorage.setItem(RACE_KEY, run.run_id);
      frames = new Frames(PLAYER_DELAY_MS);
      keys = new Keys(own.aircraft[0]?.start.speed_mps ?? 250);
      inputSeq = 0;
      throttle = 0;
      begun = false;
      const state = stateAtStart(own);
      atStart = {
        mode: "player", scenario: own, state, playSpeed: 1, trails: () => NO_TRAILS,
      };
      set({ run, scenario: own });
      await untilReady(run.run_id);
      if (turn === now) await countDown();
    } catch (error) {
      if (turn !== now) return;
      const isBusy = error instanceof ApiError && error.code === "run_active";
      const text = isBusy ? "Another race is still running, perhaps on Simulate. Stop it first." : null;
      set({ phase: "choose", error: text ?? messageOf(error) });
    }
  }

  return {
    phase: "choose",
    choice: {
      scenarioId: "quick_race", jet: "A", opponent: "rules", mode: "assisted", deadZone: 0.12,
    },
    count: 0,
    pauseReason: null,
    isLost: false,
    error: null,
    run: null,
    scenario: null,
    events: [],

    start() {
      seed = Math.floor(Math.random() * 1_000_000);
      return begin();
    },

    restart: () => begin(),

    pause(reason) {
      const { phase } = get();
      if (phase !== "racing" && phase !== "countdown") return;
      keys.releaseAll();
      delayMeter.forget();
      set({ phase: "paused", pauseReason: reason });
      if (phase !== "racing") return;
      // The jet hears that everything is released, before it stops.
      const isAssisted = get().choice.mode === "assisted";
      sendCommand(isAssisted ? keys.assist(0) : { pitch: 0, roll: 0, yaw: 0, throttle });
      connection?.send({ type: "pause" });
    },

    resume() {
      if (get().phase === "paused") void countDown();
    },

    finish() {
      if (connection === null) void get().quit();
      else connection.send({ type: "stop" });
    },

    async quit() {
      turn += 1;
      const { run, phase } = get();
      const goesOn = run !== null && phase !== "result";
      disconnect();
      keys.releaseAll();
      set({ phase: "choose", run: null, scenario: null, error: null, events: [] });
      if (goesOn) await endLeftoverRace();
    },

    press(code, at) {
      if (!keys.press(code) || get().phase !== "racing") return;
      const own = frames.sample(performance.now())?.aircraft[0];
      sendInput(); // at once, not with the next regular message
      const { bank_deg } = keys.assist(0);
      if (own && bank_deg !== 0) delayMeter.press(inputSeq, at, own.roll_deg);
      else delayMeter.forget();
    },

    release(code) {
      if (!keys.release(code)) return;
      delayMeter.forget();
      sendInput();
    },
  };
});

function momentAt(now: number): Moment | null {
  const state = frames.sample(now);
  if (atStart === null || state === null) return atStart;
  return { ...atStart, state };
}

export const playerClock = new Clock(momentAt);

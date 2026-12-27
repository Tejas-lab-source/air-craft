import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import optionsFile from "../../../config/training.options.v1.json";
import { Train } from "../pages/Train";
import { useServer } from "../store/server";
import type { ModelView, RewardRequest, TrainingOptions, TrainingRequest } from "../types";
import { ticks } from "./Chart";
import { answer } from "./Compare";
import { sorted } from "./ModelList";
import { mistakeIn } from "./NewTraining";

const DEFAULTS: Record<string, number> = {
  total_steps: 3_000_000, learning_rate: 0.0003, n_envs: 6, n_steps: 2048, batch_size: 512,
  n_epochs: 10, gamma: 0.995, gae_lambda: 0.95, clip_range: 0.2, ent_coef: 0,
  checkpoint_every_steps: 100_000, validate_every_steps: 100_000,
};
const VALUES = {
  progress_per_km: 1, waypoint: 10, time_per_decision: -0.005, fuel_per_kg: -0.1,
  smoothness: -0.05, limit: -0.05, separation: -0.05, failure: -100,
};
const OPTIONS = {
  stages: Object.entries(optionsFile.stages).map(([id, text]) => ({
    ...text, id, task: id === "1" ? "hold" : "waypoints",
    suggested_parent: id === "3" ? "waypoint-1" : null,
  })),
  parent_models: ["waypoint-1", "hold-1"],
  settings: optionsFile.settings.map((entry) => ({ ...entry, default: DEFAULTS[entry.name] })),
  reward_values: optionsFile.reward_values,
  rewards: Object.entries(optionsFile.rewards).map(([version, text]) => ({
    ...text, version: Number(version), read_only: true, based_on: null,
    honest_fuel: version === "3", values: VALUES,
  })),
  standard_reward: 3,
  inputs: optionsFile.inputs,
  training_scenarios: 1_000_000,
  cores: 12,
  steps_per_second: 1000,
} as unknown as TrainingOptions;

type Reply = { status?: number; body: unknown };

function serve(answers: Record<string, (body: never) => Reply>) {
  const asked: { route: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const route = `${init.method} ${new URL(url).pathname.replace("/api", "")}`;
    const body: unknown = init.body ? JSON.parse(init.body as string) : undefined;
    asked.push({ route, body });
    const { status = 200, body: reply } = answers[route]?.(body as never) ?? { status: 404, body: {} };
    return new Response(JSON.stringify(reply), { status });
  });
  return asked;
}

const user = userEvent.setup();
const show = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Train />
    </MemoryRouter>,
    // The routes inside the page are relative to /train.
  );

vi.mock("react-router", async (original) => {
  const real = await original<typeof import("react-router")>();
  const { Route, Routes } = real;
  return {
    ...real,
    MemoryRouter: ({ children, ...rest }: Parameters<typeof real.MemoryRouter>[0]) => (
      <real.MemoryRouter {...rest}>
        <Routes>
          <Route path="/train/*" element={children} />
        </Routes>
      </real.MemoryRouter>
    ),
  };
});

beforeEach(() => useServer.setState({ state: "online" }));
afterEach(cleanup);

describe("new training", () => {
  const BASE = {
    "GET /training-options": () => ({ body: OPTIONS }),
    "GET /training-jobs": () => ({ body: [] }),
  };
  const box = (label: string | RegExp) => screen.findByLabelText<HTMLInputElement>(label);
  const helpOf = (input: HTMLElement) =>
    document.getElementById(input.getAttribute("aria-describedby")!)?.textContent;
  const type = async (label: string | RegExp, text: string) => {
    const input = await box(label);
    await user.clear(input);
    if (text) await user.type(input, text);
    return input;
  };
  const startButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Start training" });

  it("begins with good defaults for stage 3, and says how long it takes", async () => {
    const asked = serve({ ...BASE, "POST /training-jobs": () => ({ body: {} }) });
    show("/train/new");
    expect((await box("Starting model")).value).toBe("waypoint-1");
    expect((await box("Reward version")).value).toBe("3");
    expect((await box("Name")).value).toBe("stage3-v3-1");
    expect(screen.getByText(/About 50 min, at the speed/)).toBeTruthy();
    expect(screen.getByText(/is not proof/)).toBeTruthy();
    expect(screen.getByText(/makes a new model/)).toBeTruthy();
    expect(screen.getByText(/can be slower/)).toBeTruthy();
    await user.click(startButton());
    const sent = asked.find(({ route }) => route === "POST /training-jobs")!.body as TrainingRequest;
    expect(sent).toMatchObject({
      stage: "3", parent_model: "waypoint-1", reward_version: 3, scenarios: 1_000_000, settings: {},
    });
  });

  it("explains every setting in one sentence", async () => {
    serve(BASE);
    show("/train/new");
    for (const { label, help } of optionsFile.settings) {
      expect(helpOf(await box(label))).toBe(help);
    }
  });

  it("refuses a wrong value beside its field, before anything is sent", async () => {
    const asked = serve(BASE);
    show("/train/new");
    const rate = await type("Learning rate", "5");
    expect(rate.getAttribute("aria-invalid")).toBe("true");
    expect(helpOf(rate)).toBe("Must be from 0.000001 to 0.01");
    expect(helpOf(await box("Flights at once"))).not.toContain("Must be");
    expect(startButton().disabled).toBe(true);
    const courses = await type("Training courses", "2000100"); // would reach the final test
    expect(helpOf(courses)).toContain("Must be from 1 to 1,000,000");
    expect(asked.some(({ route }) => route.startsWith("POST"))).toBe(false);
  });

  it("shows the server's refusal beside the right field, also in the folded part", async () => {
    serve({
      ...BASE,
      "POST /training-jobs": () => ({
        status: 422,
        body: { error: "invalid_request", field: "settings.batch_size", message: "Too large" },
      }),
    });
    show("/train/new");
    await box("Name");
    await user.click(startButton());
    const batch = await box("Batch size");
    await waitFor(() => expect(helpOf(batch)).toBe("Too large"));
    expect(batch.closest("details")!.open).toBe(true);
    expect(batch.getAttribute("aria-invalid")).toBe("true");
  });

  it("saves changed reward values as a new version and then uses it", async () => {
    const asked = serve({
      ...BASE,
      "POST /rewards": (wish: RewardRequest) => ({
        body: {
          version: 101, name: wish.name, help: "Made here.", read_only: false, based_on: 3,
          honest_fuel: true, values: wish.values,
        },
      }),
    });
    show("/train/new");
    await user.click(await screen.findByRole("button", { name: "Change the values" }));
    await type(/^Fuel, per kg/, "-0.3");
    expect(startButton().disabled).toBe(true); // nothing may start with values that have no name
    await type("Name of the new version", "less-fuel");
    await user.click(screen.getByRole("button", { name: "Save as a new version" }));
    await waitFor(async () => expect((await box("Reward version")).value).toBe("101"));
    const sent = asked.find(({ route }) => route === "POST /rewards")!.body as RewardRequest;
    expect(sent).toMatchObject({ name: "less-fuel", based_on: 3, values: { fuel_per_kg: -0.3 } });
    expect(startButton().disabled).toBe(false);
  });
});

describe("a model's evaluation", () => {
  const evaluation = (isGood: boolean) => ({
    seeds: "validation", stage: "3", reward_version: 3, git_commit: null, gate: "PASSED",
    gate_passed: true, score: 113.8, baseline_scores: { tuned_rules: 114.2 },
    decisions: [
      {
        baseline: "tuned_rules", accepted: isGood,
        reasons: ["yes: crash rate 0.0%, must not be higher", "NO: score difference -0.44"],
        score_difference: { mean: -0.44, low: -0.6, high: -0.3 },
      },
    ],
    report: "r", honest_fuel_kg: 140, throttle_travel: 0.1,
  });
  const model = (changes: object, card: object = {}) =>
    ({
      card: {
        model_id: "m", status: "candidate", task: "waypoints", stage: "3", evaluations: [],
        parent_model: null, steps: 1000, afterburner: false,
        training: { note: "", config: { policy_layers: [128, 128], ...DEFAULTS } }, ...card,
      },
      date: "2026-12-27T10:00:00", reward_version: 3, needs_evaluation: true, evaluating: false,
      evaluation_error: null, ...changes,
    }) as unknown as ModelView;
  const open = (view: ModelView) => {
    const asked = serve({
      "GET /models/m": () => ({ body: view }),
      "GET /training-options": () => ({ body: OPTIONS }),
      "GET /training-jobs/m/progress": () => ({ status: 404, body: { message: "no job" } }),
      "GET /work": () => ({ body: null }),
      "POST /models/m/decide": () => ({ body: view }),
    });
    show("/train/models/m");
    return asked;
  };

  it("offers no decision before the evaluation", async () => {
    open(model({}));
    expect(await screen.findByText("Nobody has judged this model yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Accept|Reject/ })).toBeNull();
    expect(await screen.findByText(/curves are on the computer where/)).toBeTruthy();
  });

  it("shows every reason, and only the button that follows from them", async () => {
    const asked = open(model({ needs_evaluation: false }, { evaluations: [evaluation(false)] }));
    expect(await screen.findByText("It does not pass, so it cannot be accepted.")).toBeTruthy();
    expect(screen.getByText(/score difference -0.44/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Accept this model" })).toBeNull();
    await user.click(await screen.findByRole("button", { name: "Reject this model" }));
    await waitFor(() => expect(asked.some(({ route }) => route.endsWith("/decide"))).toBe(true));
  });

  it("does not count an evaluation with an older reward version", async () => {
    open(model({ needs_evaluation: true }, { evaluations: [{ ...evaluation(true), reward_version: 2 }] }));
    expect(await screen.findByText(/used an older reward version/)).toBeTruthy();
  });

  it("sorts models, and puts those without a score last", () => {
    const scored = (id: string, score: number | null) =>
      model(
        { needs_evaluation: score === null },
        { model_id: id, evaluations: score === null ? [] : [{ ...evaluation(true), score }] },
      );
    const models = [scored("a", null), scored("b", 110), scored("c", 114)];
    const names = (isDown: boolean) => sorted(models, "score", isDown).map((m) => m.card.model_id);
    expect(names(true)).toEqual(["c", "b", "a"]);
    expect(names(false)).toEqual(["b", "c", "a"]);
  });
});

describe("a live training", () => {
  it("does not guess a time while the finished pilot is checked", async () => {
    vi.stubGlobal("WebSocket", class { close() {} });
    const last_validation = { type: "validation", steps: 5000, at: Date.now() / 1000 - 120 };
    serve({
      "GET /training-jobs": () => ({
        body: [{
          job: {
            job_id: "t", stage: "3", status: "running", note: "", parent_model: null,
            waypoint_reward_version: 3, config: DEFAULTS,
          },
          steps: 5000, steps_per_second: 23, seconds_left: 130_000, last_update: null,
          last_validation, has_model: false,
        }],
      }),
    });
    show("/train/trainings/t");
    expect(await screen.findByText(/Checking the best copy/)).toBeTruthy();
    expect(screen.queryByText(/left, at/)).toBeNull();
  });

  it("shows the time left, pauses, and can go on", async () => {
    const sockets: { onmessage?: (event: { data: string }) => void; close(): void }[] = [];
    vi.stubGlobal(
      "WebSocket",
      class {
        constructor() {
          sockets.push(this);
        }
        close() {}
      },
    );
    let status = "running";
    const view = () => ({
      job: {
        job_id: "t", stage: "3", status, note: "", parent_model: null, waypoint_reward_version: 3,
        config: DEFAULTS,
      },
      steps: 600_000, steps_per_second: 1000, seconds_left: 2400, last_update: null,
      last_validation: null, has_model: false,
    });
    serve({
      "GET /training-jobs": () => ({ body: [view()] }),
      "GET /training-jobs/t/progress": () => ({ body: [] }),
      "POST /training-jobs/t/pause": () => {
        status = "paused";
        return { body: view() };
      },
    });
    show("/train/trainings/t");
    expect(await screen.findByText(/About 40 min left, at 1,000 decisions/)).toBeTruthy();
    expect(screen.getByText(/You can close this page/)).toBeTruthy();
    await waitFor(() => expect(sockets).toHaveLength(1));
    const line = { type: "update", steps: 12_288, mean_reward: 90, crash_rate: 0, parts: { fuel: -9 } };
    act(() => sockets[0]!.onmessage?.({ data: JSON.stringify(line) }));
    expect(await screen.findByText("Fuel")).toBeTruthy(); // a chart for every reward part
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(await screen.findByRole("button", { name: "Resume" })).toBeTruthy();
  });
});

it("answers from the interval and not from the mean alone", () => {
  expect(answer({ low: 0.1, high: 0.6 })).toBe("really better");
  expect(answer({ low: -0.2, high: 0.6 })).toBe("no clear difference");
  expect(answer({ low: -0.6, high: -0.1 })).toBe("really worse");
});

it("checks typed numbers and draws round axis numbers", () => {
  const limits = { min: 1, max: 12, type: "integer" } as const;
  expect(["", "x", "1.5", "13", "6"].map((text) => mistakeIn(text, limits))).toEqual([
    "Enter a number", "Enter a number", "Enter a whole number", "Must be from 1 to 12", null,
  ]);
  expect(ticks(0, 97)).toEqual([0, 25, 50, 75]);
  expect(ticks(-0.3, 0.3)).toEqual([-0.2, 0, 0.2]);
});

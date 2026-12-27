// Every REST request to the server goes through this file.
import type {
  Comparison,
  ComparisonRequest,
  ErrorReply,
  Health,
  ModelView,
  ProgressLine,
  RecordingInfo,
  RewardRequest,
  RewardView,
  RunRequest,
  RunView,
  Scenario,
  ScenarioInfo,
  ScenarioReport,
  ScenarioSaved,
  ScenarioView,
  TrainingOptions,
  TrainingRequest,
  TrainingView,
  Work,
} from "../types";

export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

/** The server answered with an error, such as "There is no scenario ...". */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  /** The field that caused it, such as "settings.learning_rate", or null. */
  readonly field: string | null;

  constructor(status: number, reply: ErrorReply) {
    super(reply.message);
    this.status = status;
    this.code = reply.error;
    this.field = reply.field ?? null;
  }
}

/** There was no answer at all. */
export class OfflineError extends Error {
  constructor() {
    super("The server does not answer. Is it running?");
  }
}

async function ask(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, {
      method,
      ...(body === undefined
        ? {}
        : { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }),
    });
  } catch {
    throw new OfflineError();
  }
  if (!response.ok) {
    const reply = (await response.json().catch(() => null)) as ErrorReply | null;
    const unknown = { error: "unknown", field: null, message: `Server error ${response.status}` };
    throw new ApiError(response.status, reply?.message ? reply : unknown);
  }
  return response;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await (await ask(method, path, body)).json()) as T;
}

export const api = {
  health: () => request<Health>("GET", "/health"),
  scenarios: () => request<ScenarioInfo[]>("GET", "/scenarios"),
  scenario: (id: string) => request<ScenarioView>("GET", `/scenarios/${id}`),
  validate: (scenario: Scenario) =>
    request<ScenarioReport>("POST", "/scenarios/validate", scenario),
  save: (scenario: Scenario) => request<ScenarioSaved>("POST", "/scenarios", scenario),
  models: () => request<ModelView[]>("GET", "/models"),
  model: (id: string) => request<ModelView>("GET", `/models/${id}`),
  evaluate: (id: string) => request<ModelView>("POST", `/models/${id}/evaluate`),
  decide: (id: string) => request<ModelView>("POST", `/models/${id}/decide`),
  trainingOptions: () => request<TrainingOptions>("GET", "/training-options"),
  trainings: () => request<TrainingView[]>("GET", "/training-jobs"),
  startTraining: (job: TrainingRequest) => request<TrainingView>("POST", "/training-jobs", job),
  controlTraining: (id: string, action: "pause" | "resume" | "stop") =>
    request<TrainingView>("POST", `/training-jobs/${id}/${action}`),
  trainingProgress: (id: string) =>
    request<ProgressLine[]>("GET", `/training-jobs/${id}/progress`),
  saveReward: (reward: RewardRequest) => request<RewardView>("POST", "/rewards", reward),
  comparisons: () => request<Comparison[]>("GET", "/comparisons"),
  startComparison: (wish: ComparisonRequest) => request<Work>("POST", "/comparisons", wish),
  work: () => request<Work | null>("GET", "/work"),
  startRun: (run: RunRequest) => request<RunView>("POST", "/runs", run),
  recordings: () => request<RecordingInfo[]>("GET", "/recordings"),
  /** All lines of a recording as text. */
  recording: async (id: string) => (await ask("GET", `/recordings/${id}`)).text(),
  run: (id: string) => request<RunView>("GET", `/runs/${id}`),
};

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

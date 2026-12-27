// Every REST request to the server goes through this file.
import type {
  ErrorReply,
  Health,
  ModelView,
  RecordingInfo,
  RunRequest,
  RunView,
  Scenario,
  ScenarioInfo,
  ScenarioReport,
  ScenarioSaved,
  ScenarioView,
} from "../types";

export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

/** The server answered with an error, such as "There is no scenario ...". */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, reply: ErrorReply) {
    super(reply.message);
    this.status = status;
    this.code = reply.error;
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
  startRun: (run: RunRequest) => request<RunView>("POST", "/runs", run),
  recordings: () => request<RecordingInfo[]>("GET", "/recordings"),
  /** All lines of a recording as text. */
  recording: async (id: string) => (await ask("GET", `/recordings/${id}`)).text(),
  run: (id: string) => request<RunView>("GET", `/runs/${id}`),
};

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

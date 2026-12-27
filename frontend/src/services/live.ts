// The WebSocket of one run. It reconnects by itself until the run has ended.
import type { Command, PlayerMessage, SpectatorMessage } from "../types";
import { API_URL } from "./api";

const WAITS_MS = [500, 1000, 2000, 4000];
const UNKNOWN_RUN = 4404; // the server's own close code

export interface LiveHandlers<Message> {
  /** A connection is open. The server now repeats all events and the newest state. */
  onOpen(): void;
  onMessage(message: Message): void;
  onLost(): void;
  /** The server has restarted and forgotten the run, so trying again is useless. */
  onUnknownRun(): void;
}

const addressOf = (runId: string, view: string) =>
  `${API_URL.replace(/^http/, "ws")}/api/runs/${runId}/live?${view}`;

export class LiveConnection<Message extends SpectatorMessage | PlayerMessage> {
  private socket: WebSocket | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private failures = 0;
  private isClosed = false;
  private readonly address: string;
  private readonly handlers: LiveHandlers<Message>;

  /** `view` says who is looking, such as "view=spectator". */
  constructor(runId: string, view: string, handlers: LiveHandlers<Message>) {
    this.address = addressOf(runId, view);
    this.handlers = handlers;
    this.connect();
  }

  send(command: Command): void {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(command));
  }

  /** Call this when the run has ended or the user leaves the page. */
  close(): void {
    this.isClosed = true;
    clearTimeout(this.timer);
    this.socket?.close();
  }

  private connect(): void {
    const socket = new WebSocket(this.address);
    this.socket = socket;
    socket.onopen = () => {
      if (this.isClosed) return;
      this.failures = 0;
      this.handlers.onOpen();
    };
    socket.onmessage = (event: MessageEvent<string>) => {
      if (!this.isClosed) this.handlers.onMessage(JSON.parse(event.data) as Message);
    };
    socket.onclose = (event) => {
      if (this.isClosed) return;
      if (event.code === UNKNOWN_RUN) {
        this.isClosed = true;
        this.handlers.onUnknownRun();
        return;
      }
      this.handlers.onLost();
      const wait = WAITS_MS[Math.min(this.failures, WAITS_MS.length - 1)];
      this.failures += 1;
      this.timer = setTimeout(() => this.connect(), wait);
    };
  }
}

/** End a run that this page does not watch, and wait until it is over. */
export function stopRun(runId: string): Promise<void> {
  return new Promise((resolve) => {
    const socket = new WebSocket(addressOf(runId, "view=spectator"));
    const giveUp = setTimeout(() => socket.close(), 5000);
    socket.onopen = () => socket.send(JSON.stringify({ type: "stop" } satisfies Command));
    socket.onclose = () => {
      clearTimeout(giveUp); // the server closes when the run has ended, or when it is unknown
      resolve();
    };
  });
}

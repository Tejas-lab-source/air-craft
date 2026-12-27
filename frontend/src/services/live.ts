// The WebSocket of one run. It reconnects by itself until the run has ended.
import type { Command, SpectatorMessage } from "../types";
import { API_URL } from "./api";

const WAITS_MS = [500, 1000, 2000, 4000];
const UNKNOWN_RUN = 4404; // the server's own close code

export interface LiveHandlers {
  /** A connection is open. The server now repeats all events and the newest state. */
  onOpen(): void;
  onMessage(message: SpectatorMessage): void;
  onLost(): void;
  /** The server has restarted and forgotten the run, so trying again is useless. */
  onUnknownRun(): void;
}

export class LiveConnection {
  private socket: WebSocket | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private failures = 0;
  private isClosed = false;
  private readonly runId: string;
  private readonly handlers: LiveHandlers;

  constructor(runId: string, handlers: LiveHandlers) {
    this.runId = runId;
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
    const address = API_URL.replace(/^http/, "ws");
    const socket = new WebSocket(`${address}/api/runs/${this.runId}/live?view=spectator`);
    this.socket = socket;
    socket.onopen = () => {
      if (this.isClosed) return;
      this.failures = 0;
      this.handlers.onOpen();
    };
    socket.onmessage = (event: MessageEvent<string>) => {
      if (!this.isClosed) this.handlers.onMessage(JSON.parse(event.data) as SpectatorMessage);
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

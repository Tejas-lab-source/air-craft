// How long a key press takes. The server repeats the number of the newest command that the jet
// follows, so we know which picture is the first one with this key in it.

const KEEP = 15;

export interface Delays {
  /** From the key to the first picture that is drawn with its effect, in ms. */
  picture: number | null;
  /** From the key until the jet has turned by one degree, in ms. This includes the jet's weight. */
  movement: number | null;
  count: number;
}

const middle = (values: number[]): number | null =>
  values.length === 0 ? null : [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)]!;

export class DelayMeter {
  private readonly pictures: number[] = [];
  private readonly movements: number[] = [];
  private open: { seq: number; at: number; roll_deg: number; isSeen: boolean } | null = null;

  /** A bank key went down. `at` is the time of the key event itself. */
  press(seq: number, at: number, roll_deg: number): void {
    this.open = { seq, at, roll_deg, isSeen: false };
  }

  /** Something else happened, such as a new key or a pause, so this press tells nothing more. */
  forget(): void {
    this.open = null;
  }

  /** Call this after a picture was drawn. */
  drawn(jet: { input_seq: number | null; roll_deg: number }, now: number): void {
    const { open } = this;
    if (open === null) return;
    if (!open.isSeen && jet.input_seq !== null && jet.input_seq >= open.seq) {
      open.isSeen = true;
      keep(this.pictures, now - open.at);
    }
    if (open.isSeen && Math.abs(jet.roll_deg - open.roll_deg) >= 1) {
      keep(this.movements, now - open.at);
      this.open = null;
    }
  }

  /** The middle value, because one slow picture should not hide the usual case. */
  get delays(): Delays {
    const { pictures, movements } = this;
    return {
      picture: middle(pictures),
      movement: middle(movements),
      count: pictures.length,
    };
  }
}

function keep(list: number[], value: number): void {
  list.push(value);
  if (list.length > KEEP) list.shift();
}

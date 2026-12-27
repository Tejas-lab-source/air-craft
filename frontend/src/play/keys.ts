// Assisted flying with the keyboard. Keys only say what the player wants: the bank, the climb rate
// and the speed. The Flight Controller on the server does the flying.
import settings from "../../../config/keyboard.v1.json";

type Action = "right" | "left" | "climb" | "descend" | "faster" | "slower";

/** By the place of the key, so it works with every keyboard layout. */
const ACTIONS: Partial<Record<string, Action>> = {
  ArrowRight: "right",
  KeyD: "right",
  ArrowLeft: "left",
  KeyA: "left",
  ArrowUp: "climb",
  ArrowDown: "descend",
  KeyW: "faster",
  KeyS: "slower",
};

export interface Assist {
  bank_deg: number;
  climb_mps: number;
  speed_mps: number;
}

export class Keys {
  private readonly down = new Set<string>();
  private speed_mps: number;

  constructor(speed_mps: number) {
    this.speed_mps = speed_mps;
  }

  /** Whether this key flies the jet at all. */
  static isFlying(code: string): boolean {
    return ACTIONS[code] !== undefined;
  }

  /** True when it changes something. A held key repeats itself, which changes nothing. */
  press(code: string): boolean {
    if (!Keys.isFlying(code) || this.down.has(code)) return false;
    this.down.add(code);
    return true;
  }

  release(code: string): boolean {
    return this.down.delete(code);
  }

  /** When the window loses its focus, the browser never tells that a key went up. */
  releaseAll(): void {
    this.down.clear();
  }

  /** What the held keys ask for. Without any key: level flight at the chosen speed. */
  assist(passed_s: number): Assist {
    const change = this.balance("faster", "slower") * settings.speed_change_mps2 * passed_s;
    this.speed_mps = Math.min(
      settings.speed_max_mps,
      Math.max(settings.speed_min_mps, this.speed_mps + change),
    );
    return {
      bank_deg: this.balance("right", "left") * settings.bank_deg, // positive is right wing down
      climb_mps: this.balance("climb", "descend") * settings.climb_mps,
      speed_mps: this.speed_mps,
    };
  }

  private balance(plus: Action, minus: Action): number {
    const held = (action: Action) => [...this.down].some((code) => ACTIONS[code] === action);
    return Number(held(plus)) - Number(held(minus));
  }
}

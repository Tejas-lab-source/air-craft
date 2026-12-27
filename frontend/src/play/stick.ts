// Direct flying with a gamepad: the stick goes straight to the aircraft's own fly-by-wire.

export interface Stick {
  pitch: number;
  roll: number;
  yaw: number;
  throttle: number;
}

const THROTTLE_PER_S = 0.4;
const LEFT_TRIGGER = 6;
const RIGHT_TRIGGER = 7;

/** A released stick never rests at exactly 0. The rest of the way still covers 0 to 1. */
export function deadZone(value: number, zone: number): number {
  const size = Math.abs(value);
  if (size <= zone) return 0;
  return Math.sign(value) * Math.min(1, (size - zone) / (1 - zone));
}

/** Left stick: roll and pitch, where pulling back raises the nose. Right stick: rudder. The right
 * trigger opens the throttle and the left one closes it. Above one half, the afterburner burns. */
export function readStick(
  pad: Pick<Gamepad, "axes" | "buttons">,
  zone: number,
  throttle: number,
  passed_s: number,
): Stick {
  const axis = (index: number) => deadZone(pad.axes[index] ?? 0, zone);
  const trigger = (index: number) => pad.buttons[index]?.value ?? 0;
  const change = (trigger(RIGHT_TRIGGER) - trigger(LEFT_TRIGGER)) * THROTTLE_PER_S * passed_s;
  return {
    pitch: axis(1),
    roll: axis(0),
    yaw: axis(2),
    throttle: Math.min(1, Math.max(0, throttle + change)),
  };
}

/** The first gamepad with a stick, or null. Browsers show it only after a button was pressed. */
export function findGamepad(): Gamepad | null {
  const pads = "getGamepads" in navigator ? navigator.getGamepads() : [];
  return pads.find((pad) => pad !== null && pad.connected && pad.axes.length >= 2) ?? null;
}

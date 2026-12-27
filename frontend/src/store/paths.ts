// A path names one value of a scenario, such as "aircraft[1].fuel_kg". The form fields, the handles
// on the map and the server's error messages all use the same paths. That is what keeps them in step.
import type { Scenario } from "../types";

type Node = Record<string | number, unknown>;

function parts(path: string): (string | number)[] {
  return path
    .split(/[.[\]]+/)
    .filter((part) => part !== "")
    .map((part) => (/^\d+$/.test(part) ? Number(part) : part));
}

export function getAt(scenario: Scenario, path: string): unknown {
  return parts(path).reduce<unknown>((node, part) => (node as Node | undefined)?.[part], scenario);
}

/** A copy with one value changed. Everything else is shared with the old scenario. */
export function setAt(scenario: Scenario, path: string, value: unknown): Scenario {
  const change = (node: unknown, [first, ...rest]: (string | number)[]): unknown => {
    if (first === undefined) return value;
    const copy = (Array.isArray(node) ? [...node] : { ...(node as Node) }) as Node;
    copy[first] = change(copy[first], rest);
    return copy;
  };
  return change(scenario, parts(path)) as Scenario;
}

/** Whether a problem at `field` belongs to the part of the form at `path`. */
export function isInside(field: string, path: string): boolean {
  return field === path || field.startsWith(`${path}.`) || field.startsWith(`${path}[`);
}

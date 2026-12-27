import type { ModelView, TrainingView } from "../types";

type Status = ModelView["card"]["status"];

export const STATUS_HELP: Record<Status, string> = {
  candidate: "Trained, but not proven. It stays a candidate until it passes the evaluation.",
  accepted:
    "Proven: on 100 courses it had never trained on, it beat the tuned rules pilot, and not by chance.",
  rejected: "Evaluated, and not better than the tuned rules pilot. It can still fly.",
};

export const STATUS_NAME: Record<Status, string> = {
  candidate: "Candidate",
  accepted: "Accepted",
  rejected: "Rejected",
};

export const TRAINING_STATUS: Record<TrainingView["job"]["status"], string> = {
  running: "Running",
  paused: "Paused",
  stopped: "Stopped",
  finished: "Finished",
  failed: "Failed",
};

export const PILOT_NAMES: Record<string, string> = {
  rules: "Rules pilot",
  tuned_rules: "Tuned rules pilot",
};
export const pilotName = (id: string) => PILOT_NAMES[id] ?? id;

const PARTS: Record<string, string> = {
  progress: "Progress",
  fuel: "Fuel",
  time: "Time",
  smoothness: "Jerky control",
  limits: "Flight limits",
  separation: "Too close",
  waypoint: "Waypoints",
  failure: "Failed flights",
  height: "Height",
  heading: "Heading",
  speed: "Speed",
};
export const partName = (name: string) => PARTS[name] ?? name;

/** 5400 becomes "1 h 30 min". */
export function duration(seconds: number): string {
  if (seconds < 90) return `${Math.max(1, Math.round(seconds))} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export const day = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

export const count = (value: number) => value.toLocaleString("en-US");

export const signed = (value: number, digits = 2) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(digits)}`;

/** The evaluation that counts now: validation courses with wind, newest reward version. */
export function judgement(model: ModelView) {
  if (model.needs_evaluation) return null;
  return (
    model.card.evaluations.findLast(
      (entry) => entry.seeds === "validation" && entry.stage === "3",
    ) ?? null
  );
}

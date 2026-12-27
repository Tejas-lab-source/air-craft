// How the user wants to look at a run. It has no effect on the run itself.
import { create } from "zustand";
import type { AircraftId } from "../types";

export const CAMERAS = ["cockpit", "chase", "side", "tower", "flyby", "free"] as const;
export type CameraKind = (typeof CAMERAS)[number];
export type Quality = "low" | "high";

interface ViewState {
  is3dOpen: boolean;
  camera: CameraKind;
  follow: AircraftId;
  quality: Quality;
  showFps: boolean;
}

const SAVED = "air-craft.view";

function saved(): Partial<ViewState> {
  try {
    return JSON.parse(localStorage.getItem(SAVED) ?? "{}") as Partial<ViewState>;
  } catch {
    return {};
  }
}

export const useView = create<ViewState>()(() => ({
  is3dOpen: true,
  camera: "chase",
  follow: "A",
  quality: "high",
  showFps: false,
  ...saved(),
}));

// The settings of the computer are kept; what was looked at last is not.
useView.subscribe(({ quality, showFps, is3dOpen }) =>
  localStorage.setItem(SAVED, JSON.stringify({ quality, showFps, is3dOpen })),
);

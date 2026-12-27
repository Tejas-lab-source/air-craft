// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { markers, moveMarker } from "../map2d/content";
import { startMoment } from "../store/clock";
import { useLive } from "../store/live";
import { useSetup, whyNotReady } from "../store/setup";
import { LISTS, PRESET, VALID, fakeServer } from "../testing";
import type { Scenario } from "../types";
import { SetupPanel } from "./SetupPanel";

const FRESH = useSetup.getState();
const user = userEvent.setup();

/** The markers that the map would show for the present form. */
function mapMarker(key: string) {
  const scenario = useSetup.getState().scenario!;
  const view = { scenario, jets: startMoment(scenario).state.aircraft, trails: { A: [], B: [] }, locked: false };
  return markers(view).find((marker) => marker.key === key)!;
}

async function open(tab: string) {
  await useSetup.getState().loadLists();
  render(<SetupPanel />);
  await user.click(screen.getByRole("tab", { name: new RegExp(tab) }));
}

async function type(label: string, text: string) {
  const box = screen.getByLabelText(label);
  await user.clear(box);
  if (text !== "") await user.type(box, text);
  return box as HTMLInputElement;
}

beforeEach(() => {
  useSetup.setState(FRESH, true);
  fakeServer(LISTS);
});
afterEach(() => {
  cleanup();
  useLive.setState({ scenario: null });
});

describe("the map and the numbers stay in step", () => {
  it("shows a dragged jet in the fields", async () => {
    await open("Jet A");
    act(() =>
      useSetup.getState().change((old) => moveMarker(old, mapMarker("jet-A"), { lat: 14.1, lon: 87 })),
    );
    expect(screen.getByLabelText<HTMLInputElement>("Latitude").value).toBe("14.1");
    expect(screen.getByLabelText<HTMLInputElement>("Longitude").value).toBe("87");
  });

  it("moves the markers when numbers are typed", async () => {
    await open("Jet A");
    await type("Waypoint 2 latitude", "14.95");
    await type("Ship longitude", "87.25");
    await type("Heading", "350");
    expect(mapMarker("waypoint-A-1").lat).toBe(14.95);
    expect(mapMarker("carrier-0").lon).toBe(87.25);
    expect(mapMarker("jet-A").heading_deg).toBe(350);
  });

  it("replaces half-typed text when the jet is dragged", async () => {
    await open("Jet A");
    const box = await type("Latitude", "abc");
    expect(whyNotReady(useSetup.getState())).toMatch("Fix the marked values");
    act(() =>
      useSetup.getState().change((old) => moveMarker(old, mapMarker("jet-A"), { lat: 14.3, lon: 87 })),
    );
    expect(box.value).toBe("14.3");
    expect(useSetup.getState().typed).toEqual({});
  });
});

describe("problems", () => {
  it("shows the server's error beside the right field and blocks the start", async () => {
    fakeServer({
      ...LISTS,
      "POST /scenarios/validate": (body) =>
        (body as Scenario).aircraft[1]!.fuel_kg > 3162
          ? {
              valid: false,
              errors: [{ field: "aircraft[1].fuel_kg", message: "Too much fuel" }],
              warnings: [],
            }
          : VALID,
    });
    await open("Jet B");
    expect(whyNotReady(useSetup.getState())).toBeNull();
    const box = await type("Fuel", "9999");
    await waitFor(() => expect(box.getAttribute("aria-invalid")).toBe("true"));
    const list = document.getElementById(box.getAttribute("aria-describedby")!);
    expect(list?.textContent).toBe("Too much fuel");
    expect(screen.getByLabelText("Height").getAttribute("aria-invalid")).toBe("false");
    expect(screen.getByRole("tab", { name: /Jet B\s+1 to fix/ })).toBeTruthy();
    expect(whyNotReady(useSetup.getState())).not.toBeNull();

    await type("Fuel", "2500");
    await waitFor(() => expect(whyNotReady(useSetup.getState())).toBeNull());
    expect(box.getAttribute("aria-invalid")).toBe("false");
  });

  it.each(["", "abc", "1.2.3"])("does not send %j as a number", async (text) => {
    await open("Jet A");
    const box = await type("Fuel", text);
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByText("Enter a number")).toBeTruthy();
    expect(typeof useSetup.getState().scenario!.aircraft[0]!.fuel_kg).toBe("number");
    expect(whyNotReady(useSetup.getState())).toMatch("Fix the marked values");
  });

  it("wants a whole number as seed", async () => {
    await open("Race");
    await type("Seed", "1.5");
    expect(screen.getByText("Enter a whole number, 0 or more")).toBeTruthy();
    await type("Seed", "7");
    expect(useSetup.getState().seed).toBe(7);
    expect(whyNotReady(useSetup.getState())).toBeNull();
  });
});

it("locks every field during a run", async () => {
  await open("Jet A");
  act(() => useLive.setState({ scenario: PRESET }));
  for (const box of screen.getAllByRole("textbox")) expect(box.matches(":disabled")).toBe(true);
});

it("saves an edited preset under a new name before the start", async () => {
  const asked = fakeServer({
    ...LISTS,
    "POST /scenarios": () => ({ id: "my-race", warnings: [] }),
  });
  await useSetup.getState().loadLists();
  expect((await useSetup.getState().prepareRun())?.scenario_id).toBe("preset_4");
  expect(asked.some(({ route }) => route === "POST /scenarios")).toBe(false);

  useSetup.getState().setValue("aircraft[0].fuel_kg", 2000);
  expect((await useSetup.getState().prepareRun())?.scenario_id).toBe("my-race");
  const saved = asked.find(({ route }) => route === "POST /scenarios")!.body as Scenario;
  expect(saved.name).toBe(`${PRESET.name} (edited)`);
  expect(saved.aircraft[0]!.fuel_kg).toBe(2000);
});

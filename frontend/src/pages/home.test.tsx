import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { useReplay } from "../store/replay";
import { useServer } from "../store/server";

// The browser of these tests has no 3D, so this is also the test of a computer without it.
const answers: Record<string, unknown> = {};

beforeEach(() => {
  Object.assign(answers, { "/health": { status: "ok", busy: null }, "/recordings": [], "/models": [] });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const answer = answers[url.replace(/^.*\/api/, "")];
      if (answer === undefined) return Promise.reject(new Error("no server"));
      return Promise.resolve(new Response(JSON.stringify(answer)));
    }),
  );
  vi.stubGlobal("matchMedia", () => ({
    matches: true, addEventListener: () => {}, removeEventListener: () => {},
  }));
  useReplay.setState({ list: null, error: null, recording: null, loading: null });
  useServer.setState({ state: "checking", busy: null });
  window.history.pushState(null, "", "/");
});
afterEach(cleanup);

describe("the start page", () => {
  it("leads to the three other pages, also without 3D", async () => {
    render(<App />);
    const ways = screen.getByRole("navigation", { name: "Start here" });
    const links = [...ways.querySelectorAll("a")].map((link) => link.getAttribute("href"));
    expect(links).toEqual(["/simulate", "/play", "/train"]);
    expect(await screen.findByText(/No recordings yet/)).toBeTruthy();
    expect(await screen.findByText(/No model has beaten the tuned rules pilot yet/)).toBeTruthy();
  });

  it("shows the five latest recordings and says where the others are", async () => {
    answers["/recordings"] = Array.from({ length: 7 }, (_, i) => ({
      run_id: `run-${i}`,
      scenario: `Race ${i}`,
      pilots: { A: { type: "rules" }, B: { type: "human" } },
    }));
    render(<App />);
    expect(await screen.findByText("Race 4")).toBeTruthy();
    expect(screen.queryByText("Race 5")).toBeNull();
    expect(screen.getByText(/All 7 recordings/)).toBeTruthy();
  });

  it("stays here and shows why a recording cannot be opened", async () => {
    answers["/recordings"] = [{ run_id: "bad", scenario: "Broken", pilots: {} }];
    render(<App />);
    fireEvent.click(await screen.findByText("Broken"));
    expect(await screen.findByText(/The server does not answer/)).toBeTruthy();
    expect(window.location.pathname).toBe("/");
  });

  it("lists accepted models only", async () => {
    const model = (model_id: string, status: string) => ({
      card: { model_id, status, evaluations: [] },
      needs_evaluation: true,
      date: "2026-12-27T10:00:00Z",
    });
    answers["/models"] = [model("good", "accepted"), model("other", "candidate")];
    render(<App />);
    const link = await screen.findByRole("link", { name: "good" });
    expect(link.getAttribute("href")).toBe("/train/models/good");
    expect(screen.queryByText("other")).toBeNull();
  });

  it("says once that the server is away", async () => {
    delete answers["/health"];
    render(<App />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getAllByText(/Waiting for the server/)).toHaveLength(2);
  });
});

it("explains an unknown address", () => {
  window.history.pushState(null, "", "/nothing");
  render(<App />);
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
});

import { describe, expect, it } from "vitest";
import { progressLine } from "./progress";
import type { Step } from "../api";

const step = (kind: string, summary: string, payload: Record<string, unknown> = {}): Step => ({ id: 1, kind, summary, payload, created_at: 0 });

describe("progressLine", () => {
  it("stays quiet early on and says each line once", () => {
    expect(progressLine([], 5, 0, "sir")).toBeNull();
    expect(progressLine([], 25, 0, "sir")).toMatch(/^Still on it, sir/);
    expect(progressLine([], 25, 1, "sir")).toBeNull();
    expect(progressLine([], 80, 1, "sir")).toMatch(/Say "stop"/);
    expect(progressLine([], 9999, 3, "sir")).toBeNull();
  });
  it("names what it is doing from the latest step", () => {
    expect(progressLine([step("tool", "web_research ok", { tool: "web_research" })], 30, 0, "sir")).toContain("searching the web");
    expect(progressLine([step("tool", "x", { tool: "web_research" }), step("brain_wait", "Every AI brain is busy")], 30, 0, "sir")).toContain("free AI brain");
    expect(progressLine([step("tool", "fetch_url ok", { tool: "fetch_url" })], 30, 0, "sir")).toContain("reading the pages");
  });
});

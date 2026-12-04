import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import type { Feature, FeatureSummary } from "../api";

const mocked = vi.hoisted(() => ({
  features: vi.fn(),
  featureSummary: vi.fn(),
}));

vi.mock("../api", () => ({
  api: {
    features: mocked.features,
    featureSummary: mocked.featureSummary,
  },
}));

import { System } from "./System";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("System feature status", () => {
  it("separates automated-test coverage from live verification", async () => {
    const features: Feature[] = [
      { area: "Core", feature: "Sample tested feature", status: "tested", stage: "1" },
      { area: "Phone", feature: "Sample live integration", status: "planned", stage: "3" },
    ];
    const summary: FeatureSummary = {
      total: 2,
      by_status: { tested: 1, planned: 1 },
      automated_test_covered: 1,
      live_verified: 0,
      needs_work: 1,
      unknown_statuses: [],
      definitions: { tested: "Automated tests cover it." },
    };
    mocked.features.mockResolvedValue(features);
    mocked.featureSummary.mockResolvedValue(summary);

    render(<System health={null} />);

    await waitFor(() => expect(screen.getByTestId("feature-summary")).toBeTruthy());
    expect(screen.getByText("Registered features").parentElement?.textContent).toContain("2");
    expect(screen.getByText("Automated-test covered").parentElement?.textContent).toContain("1");
    expect(screen.getByText("Verified live").parentElement?.textContent).toContain("0");
    expect(screen.getByText("Still needs work").parentElement?.textContent).toContain("1");
    expect(screen.getByText(/A test pass is not the same as a live integration check/)).toBeTruthy();
  });
});

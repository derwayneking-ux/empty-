import { describe, expect, it } from "vitest";
import { findCallCard, handOver, takeHandedOver } from "./callCard";
import type { Step } from "../api";

const tool = (payload: Record<string, unknown>): Step => ({ id: 1, kind: "tool", summary: "phone_call ok", payload, created_at: 0 });

describe("call card from the AI", () => {
  it("finds the latest card in the steps", () => {
    expect(findCallCard([])).toBeNull();
    expect(findCallCard([tool({ tool: "web_research" })])).toBeNull();
    expect(findCallCard([tool({ call_card: { number: "+18685551234", contact: "Mom", purpose: "" } })])).toEqual({ number: "+18685551234", contact: "Mom", purpose: "" });
  });
  it("hands a card over to the HUD once", () => {
    handOver({ number: "+18685551234", contact: "Mom", purpose: "dinner" });
    expect(takeHandedOver()?.contact).toBe("Mom");
    expect(takeHandedOver()).toBeNull();
  });
});

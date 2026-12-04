import { describe, expect, it, vi } from "vitest";
import { api, greeting } from "./api";

describe("greeting", () => {
  it("follows the local time of day", () => {
    expect(greeting(new Date(2026, 0, 1, 8))).toBe("Good morning");
    expect(greeting(new Date(2026, 0, 1, 14))).toBe("Good afternoon");
    expect(greeting(new Date(2026, 0, 1, 20))).toBe("Good evening");
  });
});

describe("api client", () => {
  it("sends the anti-CSRF header and JSON body on mutations", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ run_id: "r", conversation_id: "c", mode: "fast" })));
    vi.stubGlobal("fetch", fetchMock);
    await api.submit("hi", "fast", "copilot", null);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/runs");
    expect(init.method).toBe("POST");
    expect(init.headers["x-atlas-client"]).toBe("1");
    expect(JSON.parse(init.body)).toEqual({ objective: "hi", mode: "fast", autonomy: "copilot", conversation_id: null });
  });

  it("surfaces the core's error detail", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Emergency stop is engaged." }), { status: 423 })));
    await expect(api.submit("x", "auto", "copilot")).rejects.toThrow("Emergency stop is engaged.");
  });
});

import { describe, expect, it } from "vitest";
import { ack, afterWake, isSteer, formatRate, parseLive, spokenSummary } from "./intents";

describe("Live HUD intents", () => {
  it("hears the wake word", () => {
    expect(afterWake("Atlas, make me a snake game")).toBe("make me a snake game");
    expect(afterWake("Hey Atlas what time is it")).toBe("what time is it");
    expect(afterWake("Okay Rose, present it", "Rose")).toBe("present it");
    expect(afterWake("what's the weather")).toBeNull();
  });

  it("routes building requests to Creations", () => {
    expect(parseLive("Make me a snake game")).toEqual({ kind: "create", prompt: "Make me a snake game" });
    expect(parseLive("can you build a pomodoro timer app please")?.kind).toBe("create");
    expect(parseLive("make it faster", { creationOpen: true })).toEqual({ kind: "edit", change: "make it faster" });
    expect(parseLive("make it faster")?.kind).toBe("task");
  });

  it("knows the HUD commands", () => {
    expect(parseLive("Present it on screen")).toEqual({ kind: "present" });
    expect(parseLive("walk me through it")).toEqual({ kind: "present" });
    expect(parseLive("next")).toEqual({ kind: "next" });
    expect(parseLive("clear view")).toEqual({ kind: "clear" });
    expect(parseLive("go to sleep")).toEqual({ kind: "sleep" });
    expect(parseLive("call +1 (868) 555-1234")).toEqual({ kind: "call", number: "+18685551234", purpose: "" });
    expect(parseLive("call 868 555 1234 and book a table for two at 7")).toEqual({ kind: "call", number: "8685551234", purpose: "book a table for two at 7" });
    expect(parseLive("call Mom")).toEqual({ kind: "callContact", name: "Mom", purpose: "" });
    expect(parseLive("ring my brother and tell him I'm running late")).toEqual({ kind: "callContact", name: "my brother", purpose: "tell him I'm running late" });
    expect(parseLive("call Kevin Ali")).toEqual({ kind: "callContact", name: "Kevin Ali", purpose: "" });
    expect(parseLive("call it a day")?.kind).toBe("task");
    expect(parseLive("practice a call")).toEqual({ kind: "callAssist" });
    expect(parseLive("let's test call answering")).toEqual({ kind: "callAssist" });
    expect(parseLive("open call assistant")).toEqual({ kind: "callAssist" });
    expect(parseLive("show me the earth")).toEqual({ kind: "earth", text: "show me the earth" });
    expect(parseLive("show me my creations")).toEqual({ kind: "creations" });
    expect(parseLive("open arcade")).toEqual({ kind: "arcade" });
    expect(parseLive("show me the games")).toEqual({ kind: "arcade" });
    expect(parseLive("let's play a game")).toEqual({ kind: "arcade" });
    expect(parseLive("make me a game")?.kind).toBe("create");
    expect(parseLive("look at my screen and tell me what this error means")?.kind).toBe("look");
    expect(parseLive("what am I looking at")).toEqual({ kind: "look", question: "what am I looking at" });
  });

  it("sends everything else to the task engine and flags research", () => {
    expect(parseLive("research the state of VR")).toEqual({ kind: "task", text: "research the state of VR", research: true });
    expect(parseLive("what's on my calendar")).toEqual({ kind: "task", text: "what's on my calendar", research: false });
    expect(parseLive("")).toBeNull();
  });

  it("keeps spoken replies short and plain", () => {
    const long = "First point here. Second point with **bold** and [a link](https://x.y). " + "More words. ".repeat(60);
    const s = spokenSummary(long);
    expect(s.length).toBeLessThanOrEqual(260);
    expect(s).toContain("a link");
    expect(s).not.toContain("**");
    expect(ack("79", false, 0)).toBe("On it, 79.");
    expect(ack("", true, 0)).toBe("Building it now, boss.");
    expect(formatRate(2048)).toBe("2.0 KB/s");
  });
});

describe("isSteer", () => {
  it("spots a correction for the running task", () => {
    for (const t of ["No, use Edge instead", "actually make it two pages", "wait, not that one", "do it in Word", "send it to Mom instead"])
      expect(isSteer(t)).toBe(true);
    for (const t of ["what's the weather", "play Usher", "open notepad"]) expect(isSteer(t)).toBe(false);
  });
});

describe("phone calls said the way people say them (laptop log, 26 Nov)", () => {
  it("understands polite and roundabout call requests", () => {
    expect(parseLive("Make a phone call for me")).toEqual({ kind: "callWho" });
    expect(parseLive("make a phone call")).toEqual({ kind: "callWho" });
    expect(parseLive("Um, I'll give you a number")).toEqual({ kind: "callWho" });
    expect(parseLive("can you call Mom for me please")).toEqual({ kind: "callContact", name: "Mom", purpose: "" });
    expect(parseLive("make a call to my brother")).toEqual({ kind: "callContact", name: "my brother", purpose: "" });
    expect(parseLive("give Kevin a call")).toEqual({ kind: "callContact", name: "Kevin", purpose: "" });
    expect(parseLive("868-340-7090 and tell them I am calling them")?.kind).toBe("call");
    expect(parseLive("the number is 868 340 7090, call it")).toEqual({ kind: "call", number: "8683407090", purpose: "" });
  });
  it("takes the answer to 'who should I call?'", () => {
    expect(parseLive("I'll give you the number. It is 868-340-7090", { awaitingCall: true })).toEqual({ kind: "call", number: "8683407090", purpose: "" });
    expect(parseLive("my mom", { awaitingCall: true })).toEqual({ kind: "callContact", name: "my mom", purpose: "" });
    expect(parseLive("never mind", { awaitingCall: true })?.kind).toBe("cancel");
    expect(parseLive("I'll give you the number. It is 868-340-7090")?.kind).not.toBe("call"); // no question asked, no call word
  });
});

describe("things that sound like calls but aren't (bug hunt 27 Nov)", () => {
  it("doesn't open a call card", () => {
    for (const l of ["phone link isn't working", "ring ring", "my phone is dead", "call it a day", "phone number please"])
      expect(parseLive(l)?.kind, l).not.toMatch(/^call/);
  });
  it("stop talking stops", () => {
    for (const l of ["stop talking", "shut up", "be quiet", "that's enough"]) expect(parseLive(l)?.kind, l).toBe("cancel");
  });
  it("emergency numbers point to the phone", () => {
    expect(parseLive("call 911")).toEqual({ kind: "emergency", number: "911" });
    expect(parseLive("dial 999")).toEqual({ kind: "emergency", number: "999" });
  });
  it("real calls still work", () => {
    expect(parseLive("phone mom")?.kind).toBe("callContact");
    expect(parseLive("can you ring my brother for me")?.kind).toBe("callContact");
  });
});

import { describe, expect, it } from "vitest";
import { afterEcho, isEcho, isNoise } from "./heard";

describe("lines to ignore (laptop log, 26 Nov)", () => {
  it("drops speech-to-text guesses made from noise", () => {
    for (const t of ["¡Suscríbete al canal", "Og þú laxur til að make some pancakes", "Thanks for watching!", "you", "Então,", "Um"])
      expect(isNoise(t)).toBe(true);
    for (const t of ["research the best laptop under 800 dollars", "what's seven plus seven", "call Mom", "Thank you, Atlas, now check the news"])
      expect(isNoise(t)).toBe(false);
  });
  it("drops Atlas's own voice heard back, keeps the person's", () => {
    const said = ["On it, dear Wayne.", "Just hanging out, ready to help you with whatever you need next, king."];
    expect(isEcho("On it, dear Wayne", said)).toBe(true);
    expect(isEcho("ready to help you with whatever you need", said)).toBe(true);
    expect(isEcho("research flights to Miami", said)).toBe(false);
    expect(isEcho("what are you doing", said)).toBe(false);
  });
});

describe("commands Atlas told you to say are not echo (bug hunt 27 Nov)", () => {
  it("keeps short commands", () => {
    const said = ['Done, sir. 3 blocks, 4 sources. Say "present it" when you\'re ready.', "Going quiet. Say stop to cancel."];
    expect(isEcho("present it", said)).toBe(false);
    expect(isEcho("Stop.", said)).toBe(false);
    expect(isEcho("Done sir three blocks four sources say present it when you're ready", said)).toBe(true);
  });
});

describe("talking over Atlas keeps what the person said (echo salvage)", () => {
  const said = ['Done, sir. 3 blocks, 4 sources. Say "present it" when you\'re ready.', "It's 31 degrees and sunny in Port of Spain."];
  it("drops the echo at the start and keeps the rest", () => {
    expect(afterEcho("say present it when you're ready. What's the weather tomorrow?", said)).toBe("What's the weather tomorrow?");
    expect(afterEcho("three blocks four sources say present it when you're ready present it", said)).toBe("present it");
    expect(afterEcho("and sunny in Port of Spain stop", said)).toBe("stop");
  });
  it("tolerates one misheard word in the echo", () => {
    expect(afterEcho("degrees and funny in Port of Spain call Mom", said)).toBe("call Mom");
  });
  it("says when it was only Atlas's voice", () => {
    expect(afterEcho("Done sir three blocks four sources say present it when you're ready", said)).toBe("");
  });
  it("leaves speech that doesn't start with Atlas's words alone", () => {
    expect(afterEcho("research flights to Miami", said)).toBeNull();
    expect(afterEcho("present it", said)).toBeNull();
    expect(afterEcho("is it sunny in Port of Spain", said)).toBeNull();
    expect(afterEcho("", said)).toBeNull();
  });
});

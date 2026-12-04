import { describe, expect, it } from "vitest";
import { isNoise, shouldSpeak } from "./callText";

describe("call assistant helpers", () => {
  it("ignores recognition of background noise", () => {
    for (const t of ["", "  ", "...", "[music]", "(background noise)", "[BLANK_AUDIO]", "Thank you.", "uh", "Hmm", "mm"]) expect(isNoise(t)).toBe(true);
    for (const t of ["Hi, it's Dana", "no", "yes please", "Uh, is Derwayne there?"]) expect(isNoise(t)).toBe(false);
  });

  it("speaks each streamed sentence once, for the right call only", () => {
    const e = { type: "speech", run_id: "cs_1", text: "Sure.", turn: 3 };
    expect(shouldSpeak(e, "cs_1", 2)).toBe(true);
    expect(shouldSpeak(e, "cs_1", 3)).toBe(false); // that reply was already said in full: a late sentence is dropped
    expect(shouldSpeak(e, "cs_2", 2)).toBe(false);
    expect(shouldSpeak({ ...e, text: "" }, "cs_1", 2)).toBe(false);
  });
});

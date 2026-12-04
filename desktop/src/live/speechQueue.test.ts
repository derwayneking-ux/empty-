import { describe, expect, it } from "vitest";
import { unsaid } from "./speechQueue";

describe("unsaid", () => {
  it("says only what the stream did not cover", () => {
    expect(unsaid("Paris is the capital. It is on the Seine.", "Paris is the capital.")).toBe("It is on the Seine.");
    expect(unsaid("Paris is the capital.", "Paris is the  capital.")).toBe("");
  });
  it("says the whole answer when nothing streamed or the answer changed after checking", () => {
    expect(unsaid("Done.", undefined)).toBeNull();
    expect(unsaid("Correction: I did not save it.", "I saved it.")).toBeNull();
  });
});

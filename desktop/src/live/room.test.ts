import { describe, expect, it } from "vitest";
import { findWake, likeness, RoomTalk, withRoomTalk } from "./room";

describe("hearing the name anywhere", () => {
  it("still handles the name at the start, like before", () => {
    expect(findWake("Atlas, make me a snake game")).toEqual({ request: "make me a snake game", at: "start" });
    expect(findWake("Hey Atlas what time is it")).toEqual({ request: "what time is it", at: "start" });
    expect(findWake("Okay Rose, present it", "Rose")).toEqual({ request: "present it", at: "start" });
    expect(findWake("Atlas")).toEqual({ request: "", at: "start" });
  });

  it("hears the name at the end or in the middle", () => {
    expect(findWake("What do you think, Atlas?")).toEqual({ request: "What do you think?", at: "inside" });
    expect(findWake("Can you, Atlas, check the weather for tomorrow")).toEqual({ request: "Can you, check the weather for tomorrow", at: "inside" });
    expect(findWake("so is it going to rain atlas")?.request).toBe("so is it going to rain");
  });

  it("forgives a close mishearing of the name", () => {
    expect(findWake("Atlus, what's the time")?.request).toBe("what's the time");
    expect(findWake("hey attlas open the browser")?.request).toBe("open the browser");
  });

  it("does not wake on other talk or look-alike words", () => {
    expect(findWake("what's the weather")).toBeNull();
    expect(findWake("alas, we lost the match")).toBeNull();
    expect(findWake("I bought a road atlases set")).toBeNull();
    expect(findWake("the glass is on the table")).toBeNull();
    expect(findWake("first class tickets")).toBeNull();
    expect(findWake("an atlasphere ride")).toBeNull();
    expect(findWake("")).toBeNull();
  });

  it("measures word likeness", () => {
    expect(likeness("atlas", "atlas")).toBe(1);
    expect(likeness("atlas", "atlus")).toBeGreaterThanOrEqual(0.78);
    expect(likeness("atlas", "alice")).toBeLessThan(0.78);
  });
});

describe("talk overheard in the room", () => {
  it("keeps only the last two minutes, and clears once taken", () => {
    const room = new RoomTalk();
    room.add("We could have a picnic tomorrow", 0);
    room.add("Depends on the weather", 100_000);
    room.add("Should we plan something indoors instead?", 130_000);
    expect(room.take(140_000)).toEqual(["Depends on the weather", "Should we plan something indoors instead?"]);
    expect(room.take(140_000)).toEqual([]);
  });

  it("caps how much is sent, keeping the newest lines", () => {
    const room = new RoomTalk(120_000, 12, 30);
    room.add("an old line that is quite long", 1);
    room.add("newer line", 2);
    room.add("newest", 3);
    expect(room.take(4)).toEqual(["newer line", "newest"]);
  });

  it("puts the room talk in front of the request only when there is some", () => {
    expect(withRoomTalk("What do you think?", [])).toBe("What do you think?");
    const sent = withRoomTalk("What do you think?", ["We could have a picnic tomorrow", "Depends on the weather"]);
    expect(sent).toContain('"Depends on the weather"');
    expect(sent.endsWith("Request: What do you think?")).toBe(true);
  });
});

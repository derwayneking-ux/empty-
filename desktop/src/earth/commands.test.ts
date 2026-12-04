import { describe, expect, it } from "vitest";
import { clean, isGlobalEarthCommand, parseEarthCommand } from "./commands";

describe("Earth commands", () => {
  it("understands the phrases from the demo", () => {
    expect(parseEarthCommand("Show me the earth")).toEqual({ kind: "open" });
    expect(parseEarthCommand("Alright Atlas, the satellite view")).toEqual({ kind: "style", style: "satellite" });
    expect(parseEarthCommand("and you can spin")).toEqual({ kind: "spin", on: true });
    expect(parseEarthCommand("Hey Jarvis, show me New York.")).toEqual({ kind: "place", query: "new york" });
    expect(parseEarthCommand("take me to Port of Spain please")).toEqual({ kind: "place", query: "port of spain" });
  });

  it("handles layers, zoom and styles", () => {
    expect(parseEarthCommand("show me earthquakes")).toEqual({ kind: "layer", layer: "quakes", on: true });
    expect(parseEarthCommand("hide the earthquakes")).toEqual({ kind: "layer", layer: "quakes", on: false });
    expect(parseEarthCommand("where is the space station")).toEqual({ kind: "layer", layer: "iss", on: true });
    expect(parseEarthCommand("stop spinning")).toEqual({ kind: "spin", on: false });
    expect(parseEarthCommand("zoom out")).toEqual({ kind: "globe" });
    expect(parseEarthCommand("back to the globe")).toEqual({ kind: "globe" });
    expect(parseEarthCommand("closer")).toEqual({ kind: "zoom", dir: "in" });
    expect(parseEarthCommand("hologram view")).toEqual({ kind: "style", style: "hologram" });
    expect(parseEarthCommand("show me Tokyo on the map")).toEqual({ kind: "place", query: "tokyo" });
  });

  it("leaves ordinary requests for the task engine", () => {
    expect(parseEarthCommand("write a summary of my notes")).toBeNull();
    expect(parseEarthCommand("")).toBeNull();
    expect(isGlobalEarthCommand("show me my downloads folder")).toBeNull(); // a place only counts with "on the map"
    expect(isGlobalEarthCommand("show me Paris on the map")).toEqual({ kind: "place", query: "paris" });
    expect(isGlobalEarthCommand("show me the earth")).toEqual({ kind: "open" });
  });

  it("strips the wake word and politeness", () => {
    expect(clean("Okay Atlas, open the globe please.")).toBe("open the globe");
  });
});

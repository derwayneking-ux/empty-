import test from "node:test";
import assert from "node:assert/strict";
import { CAMERA_SCAN_PRESETS } from "./camera-presets.mjs";

test("camera offers the three one-shot scan actions with explicit uncertainty handling", () => {
  assert.deepEqual(CAMERA_SCAN_PRESETS.map((preset) => preset.id), ["identify", "read-text", "explain"]);
  assert.match(CAMERA_SCAN_PRESETS[0].question, /If you are unsure, say so/);
  assert.match(CAMERA_SCAN_PRESETS[1].question, /instead of guessing/);
  assert.match(CAMERA_SCAN_PRESETS[2].question, /Do not infer private details/);
  assert.ok(CAMERA_SCAN_PRESETS.every((preset) => preset.question.length < 300));
});

test("scan prompt text cannot be mutated between camera controls", () => {
  assert.equal(Object.isFrozen(CAMERA_SCAN_PRESETS), true);
  assert.ok(CAMERA_SCAN_PRESETS.every(Object.isFrozen));
});

import test from "node:test";
import assert from "node:assert/strict";
import { attachCameraStream, releaseCameraStream } from "./camera-stream.mjs";

test("camera cleanup stops every track and detaches the preview", () => {
  for (let run = 0; run < 1000; run += 1) {
    const stopped = [0, 0, 0];
    const stream = { getTracks: () => stopped.map((_, i) => ({ stop: () => { stopped[i] += 1; } })) };
    const video = { srcObject: stream };
    releaseCameraStream(stream, video);
    assert.deepEqual(stopped, [1, 1, 1]);
    assert.equal(video.srcObject, null);
  }
});

test("cleanup still releases other tracks if one track throws", () => {
  const stopped = [0, 0, 0];
  const stream = { getTracks: () => [
    { stop: () => { stopped[0] += 1; throw new Error("mock device error"); } },
    { stop: () => { stopped[1] += 1; } },
    { stop: () => { stopped[2] += 1; } },
  ] };
  const video = { srcObject: stream };
  releaseCameraStream(stream, video);
  assert.deepEqual(stopped, [1, 1, 1]);
  assert.equal(video.srcObject, null);
});

test("cleanup does not detach a different camera stream from the preview", () => {
  const current = { getTracks: () => [] };
  const newer = { getTracks: () => [] };
  const video = { srcObject: newer };
  releaseCameraStream(current, video);
  assert.equal(video.srcObject, newer);
});

test("a stream granted after camera-off is immediately released instead of attached", () => {
  const stopped = [0, 0];
  const stream = { getTracks: () => stopped.map((_, i) => ({ stop: () => { stopped[i] += 1; } })) };
  const video = { srcObject: null };
  const attached = attachCameraStream(stream, video, () => true);
  assert.equal(attached, false);
  assert.deepEqual(stopped, [1, 1]);
  assert.equal(video.srcObject, null);
});

test("a live camera request attaches the stream to its preview", () => {
  const stream = { getTracks: () => [] };
  const video = { srcObject: null };
  assert.equal(attachCameraStream(stream, video, () => false), true);
  assert.equal(video.srcObject, stream);
});

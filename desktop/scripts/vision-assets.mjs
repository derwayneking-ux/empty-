// Puts the free, on-device camera models and MediaPipe's runtime into public/vision before a build.
// Nothing here runs at Atlas's run time: the files are bundled, so the camera works without downloading anything.
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "public", "vision");
mkdirSync(out, { recursive: true });

const wasm = join(root, "node_modules", "@mediapipe", "tasks-vision", "wasm");
for (const f of ["vision_wasm_internal.js", "vision_wasm_internal.wasm", "vision_wasm_nosimd_internal.js", "vision_wasm_nosimd_internal.wasm"]) {
  copyFileSync(join(wasm, f), join(out, f));
}

const MODELS = {
  "efficientdet_lite0.tflite": [
    "https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite",
    "0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb",
  ],
  "gesture_recognizer.task": [
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task",
    "97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482",
  ],
};
const sha = (b) => createHash("sha256").update(b).digest("hex");
for (const [name, [url, want]] of Object.entries(MODELS)) {
  const path = join(out, name);
  if (existsSync(path) && sha(readFileSync(path)) === want) continue;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`Couldn't download ${name}: ${r.status}`);
  const buf = Buffer.from(await r.arrayBuffer());
  if (sha(buf) !== want) throw new Error(`${name} didn't match its checksum; not using it.`);
  writeFileSync(path, buf);
}
console.log("vision assets ready in public/vision");

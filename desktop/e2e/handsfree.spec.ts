import { expect, test } from "@playwright/test";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

// Hands-free, from the microphone to the spoken answer, against the real core (scripted test model).
// Real: Chromium's microphone (a fake capture device playing a sound file), Atlas's voice detector, the upload to
// /api/voice/stt, the intent parsing, the research task, the report and what Atlas says.
// SIMULATED: Whisper itself (no Groq key and no internet here), so /api/voice/stt answers with the words a person would say.

function speechLikeWav(path: string) {
  // 1.5 s quiet, 1.6 s of a wobbling 220 Hz tone (loud like a voice), 6 s quiet; 16 kHz mono 16-bit.
  const rate = 16000;
  const n = Math.round(rate * 9.1);
  const data = Buffer.alloc(n * 2);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const on = t > 1.5 && t < 3.1;
    const v = on ? 0.45 * Math.sin(2 * Math.PI * 220 * t) * (0.7 + 0.3 * Math.sin(2 * Math.PI * 5 * t)) : 0;
    data.writeInt16LE(Math.round(v * 32767), i * 2);
  }
  const h = Buffer.alloc(44);
  h.write("RIFF", 0); h.writeUInt32LE(36 + data.length, 4); h.write("WAVE", 8); h.write("fmt ", 12);
  h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(rate, 24);
  h.writeUInt32LE(rate * 2, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write("data", 36); h.writeUInt32LE(data.length, 40);
  writeFileSync(path, Buffer.concat([h, data]));
}

const wav = join(tmpdir(), `atlas-speech-${process.pid}.wav`);
speechLikeWav(wav);

test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${wav}`, "--autoplay-policy=no-user-gesture-required"] },
  permissions: ["microphone"],
});

test("a spoken research request is heard, researched and answered", async ({ page }) => {
  test.setTimeout(90_000);
  const uploads: number[] = [];
  // The core has no Groq key here, so it reports voice as unavailable. Say it is, and answer as Whisper would.
  await page.route("**/api/health", async (route) => {
    const r = await route.fetch();
    const body = await r.json();
    await route.fulfill({ response: r, json: { ...body, stt_configured: true } });
  });
  await page.route("**/api/voice/stt", async (route) => {
    uploads.push(route.request().postDataBuffer()?.length ?? 0);
    // The fake microphone loops its file, so the same "sentence" arrives again; the second time it is silence-ish noise.
    await route.fulfill({ json: { text: uploads.length === 1 ? "Research the state of VR headsets." : "Thank you." } });
  });
  await page.addInitScript(() => localStorage.setItem("atlas.voice.mode", "voice"));
  await page.goto("/");
  await page.getByTestId("enter-live").click();
  await page.getByTestId("toggle-subtitles").click();
  await page.getByTestId("toggle-heard").click();

  await expect(page.getByTestId("hands-free")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("hands-free")).toContainText(/LISTENING|HEARING/);

  // The voice detector picks the tone up as speech and sends it to be transcribed.
  await expect.poll(() => uploads.length, { timeout: 20_000 }).toBeGreaterThan(0);
  expect(uploads[0]).toBeGreaterThan(5_000); // real audio, not an empty upload

  // What was heard is shown, the research runs as a task, and Atlas says it is done.
  await expect(page.getByText("Research the state of VR headsets.")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/blocks, \d+ sources/)).toBeVisible({ timeout: 30_000 });
  // "Thank you." is a Whisper noise line: it must not start a second task.
  const runs = (await (await page.request.get("/api/runs")).json()) as { objective: string; mode: string }[];
  expect(runs.filter((r) => /state of vr headsets/i.test(r.objective))).toHaveLength(1); // asked once, not twice
  expect(runs.filter((r) => /thank you/i.test(r.objective))).toHaveLength(0);
});

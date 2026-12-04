# Local voice benchmark for the call assistant (2026-11-25)

Measured, not estimated: a 4-core cloud Linux container, CPU only, 16 GB RAM. Your PC will differ.
Five call-assistant lines per voice; one warm-up line not counted. "First sentence" is the time to make the
audio for the first sentence, which is roughly how long the caller waits before Atlas starts talking
(the model's own thinking time comes on top). RTF below 1 means faster than real time.

| Engine | Voice | First sentence (avg) | RTF (avg) | Peak RAM | Load | Licence |
|---|---|---|---|---|---|---|
| Kokoro 82M (kokoro-onnx) | bm_george (British male) | 0.61 s | 0.30 | 625 MB | 1.2 s | Apache 2.0 |
| Kokoro | bm_lewis (British male) | 0.69 s | 0.33 | 628 MB | 1.1 s | Apache 2.0 |
| Kokoro | am_michael (US male) | 0.62 s | 0.30 | 630 MB | 1.0 s | Apache 2.0 |
| Kokoro | af_heart (US female) | 0.51 s | 0.28 | 614 MB | 1.1 s | Apache 2.0 |
| Piper | en-gb-alan-low | 0.05 s | 0.03 | 224 MB | 0.5 s | code MIT; voice data: see mimic3 licence |
| Piper | en-us-lessac-medium | 0.05 s | 0.03 | 211 MB | 0.5 s | code MIT; voice data: Blizzard 2013 licence (research use) |
| Piper | en-us-ryan-high | 0.28 s | 0.19 | 285 MB | 0.7 s | CC BY-NC-SA 4.0 (non-commercial) |

While synthesising, both engines use nearly all 4 cores for a moment (3.1 to 3.7 cores on average across the run).

Not measured here:
- Naturalness, expressiveness and consistency. These are judged by listening; the samples are in the project
  files under atlas/voice-samples (line 1 is the greeting, line 3 the emergency line).
- Fish Audio: no key in this environment, so its speed was not measured. It is a paid, per-use cloud service.
- XTTS v2: not tried. Its model licence (Coqui Public Model License) is non-commercial; fine for personal use,
  but it is large and slow on CPU.
- Interruption responsiveness: the same for every engine in Atlas, because stopping is done by the player, not
  the engine.

First impression (an opinion, not a measurement): Kokoro sounds clearly more human than Piper; Piper is
near-instant but flatter. Kokoro is fast enough to speak sentence by sentence while the reply is still being
written, so the recommended setup is Kokoro as the free local voice, Piper as a light fallback, Fish as an
optional paid upgrade with its cost shown.

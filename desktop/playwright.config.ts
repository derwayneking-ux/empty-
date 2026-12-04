import { defineConfig } from "@playwright/test";
import { mkdtempSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

// The e2e suite drives the real UI against the real core service. The only stand-in is the
// language model: the core runs with its scripted test provider (shown in the UI as a banner).
// Config is evaluated in the runner and in each worker; share one temp root between them.
const root = process.env.E2E_ROOT ?? (process.env.E2E_ROOT = mkdtempSync(join(tmpdir(), "atlas-e2e-")));
const ws = join(root, "workspace");
mkdirSync(ws, { recursive: true });
process.env.E2E_WORKSPACE = ws;
const py = process.env.ATLAS_PYTHON ?? resolve(here, "../.venv/bin/python");

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:8799", trace: "off" },
  webServer: {
    command: `${py} -m atlas_core --port 8799`,
    cwd: resolve(here, "../core"),
    url: "http://127.0.0.1:8799/api/health",
    reuseExistingServer: false,
    env: {
      ASSISTANT_LLM_PROVIDER: "scripted",
      ASSISTANT_DATA_DIR: join(root, "data"),
      ASSISTANT_WORKSPACE: ws,
      ASSISTANT_READ_ROOTS: root,
      ASSISTANT_USER_NAME: "Tester",
      GROQ_API_KEY: "",
      FISH_AUDIO_API_KEY: "",
      ATLAS_PHONE_PORT: "8798",
      ATLAS_PHONE_SIM: "1", // a simulated Phone Link: the real call flow and UI, nothing is dialled
    },
  },
});

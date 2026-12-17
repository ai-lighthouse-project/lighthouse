// Notepad's browser tests, as an app's own repository runs them (lighthouse/testing/README.md): a platform of
// an installed Lighthouse, on its test home, with this folder installed as an app and no other (`serve --app .`), and
// Lighthouse's Playwright helpers linked in at e2e/lighthouse (`e2e_path --link`). LIGHTHOUSE_PYTHON: the Python Lighthouse is
// installed in (default python3); LIGHTHOUSE_E2E_PORT: the platform's port, by default 27900 -- below the ports a system
// hands out itself, and no other app's (lighthouse/testing/README.md, "Browser tests").
import { defineConfig, devices } from "@playwright/test";
import { execFileSync } from "node:child_process";

const PYTHON = process.env.LIGHTHOUSE_PYTHON || "python3";
const PORT = Number(process.env.LIGHTHOUSE_E2E_PORT || 27900);
execFileSync(PYTHON, [
  "-m",
  "lighthouse.testing.e2e_path",
  "--link",
  "e2e/lighthouse",
]);

const USE = {
  baseURL: `http://127.0.0.1:${PORT}`,
  viewport: { width: 1300, height: 900 },
  locale: "en-US",
  timezoneId: "UTC",
  trace: "retain-on-failure" as const,
};

export default defineConfig({
  testDir: "e2e",
  workers: 1, // one platform, one home
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...USE,
        channel: process.env.PW_CHANNEL || undefined,
      },
    },
    { name: "firefox", use: { ...devices["Desktop Firefox"], ...USE } },
    { name: "webkit", use: { ...devices["Desktop Safari"], ...USE } },
  ],
  webServer: {
    command: `${PYTHON} -m lighthouse.testing.serve --app . --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/home`,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: "ignore",
    stderr: "pipe",
    // stopped as Ctrl-C stops it -- it stops its platform and removes its home -- not killed, which left the platform's
    // processes stopping after the run (2026-12-09)
    gracefulShutdown: { signal: "SIGTERM", timeout: 60_000 },
    // its home's logs said on its output as it ends (serve.py's doc): what a failure's reader needs, the home gone
    env: { LIGHTHOUSE_SERVE_SAY_LOGS: "1" },
  },
});

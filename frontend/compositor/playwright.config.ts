// Browser tests of the platform (DESIGN.md, "The front end"): the page as a reader uses it, on a home of
// recorded sessions (tests/web_home.py), at a fixed clock and zone so every run draws the same page -- in each of the
// three engines: Chromium (Chrome's, the desktop app's), Firefox, and WebKit (Safari's). Screenshots are kept per
// platform, Chromium's only: the other engines draw the same page with their own fonts' rendering, a pixel off here and
// there, so their projects ignore screenshots (and check the rest of each test).
//
// Each worker runs on a platform of its own (e2e/platforms.ts, e2e/test.ts's `platform`): started as the worker
// starts, on a fresh home of its project's kind (`homeKind`), at ports of its own, its clock the tests' -- so the
// workers run side by side, none seeing what another's tests change -- on the TypeScript platform. DESIGN.md, "Browser
// tests in parallel".
//
//   pnpm e2e                      run them in each engine (scripts/e2e.mjs: built first, then one run of every
//                                 project; LIGHTHOUSE_PYTHON: the Python with Lighthouse's dependencies, default python3)
//   pnpm e2e --workers 6          that many workers (default E2E_WORKERS, else 2 on CI, else min(4, cores / 2))
//   pnpm e2e --engine chromium    one engine's four projects; e2e/list.spec.ts ...: those spec files alone
//   pnpm e2e --project=webkit     in one project (chromium, firefox, webkit: the host's tests; chromium-bare, ...:
//                                 the host with no app). Each app's own browser tests are in its repository, and the
//                                 file editor's in lighthouse-fileedit's
//   pnpm e2e:update               write the screenshots again, after a change meant to change them (Chromium's), on
//                                 what scripts/e2e.mjs builds
//   PW_CHANNEL=chrome pnpm e2e    Chromium's in the installed Google Chrome, without Playwright's own browser
//
// Chromium's page as shipped: each app's panel in a process of its own (api/apps.py's Origin-Agent-Cluster) -- but for
// the spec files that call oneProcess() (lighthouse/testing/e2e/test.ts): their hovers, drags and pulls across frames ask of Playwright's
// pointer what it can't do across processes.
//
// Playwright's Firefox and WebKit: `corepack pnpm exec playwright install firefox webkit`. A test that can't run in an
// engine for a reason outside the platform skips it there, saying why (`skipIn`, e2e/test.ts), or the one check that
// can't:
//   Firefox, WebKit   idle.spec (and long-lists.spec's layout count): layouts counted by Chrome's DevTools Protocol
import { defineConfig, devices } from "@playwright/test";
import os from "node:os";
import type { HomeKind } from "./e2e/platforms";

// The workers, each a browser and a platform (a supervisor, the log, agent and context services, the web server and
// its apps' processes): E2E_WORKERS, else 2 on CI (a runner's 2 vCPUs), else half this machine's cores, at most 4
const WORKERS =
  Number(process.env.E2E_WORKERS) ||
  (process.env.CI ? 2 : Math.min(4, Math.max(1, Math.floor(os.availableParallelism() / 2))));
// Four kinds of home, a project each per engine (e2e/platforms.ts): the host's, with the test apps alone (tests/apps/:
// Notepad, Scribe, Shelf, Memo), for the host's own tests; one with no app at all, for the host's flows with none:
// BARE_SPECS. None reads Lighthouse's index of apps (LIGHTHOUSE_APPS_INDEX empty): a first run installs nothing, from nowhere
const BARE_SPECS = [/\/no-apps\.spec\.ts$/];
// One for the platform's own: what apps add to the shared screen and dragging between them (protocol 1.4) -- Beacon
// (tests/platform_apps/), whose palette's button would show on every other test's page -- and the screen's own places,
// each a first party app's (tests/first_party_apps/: found where they are, first party as a test makes one)
const PLATFORM_SPECS = [/\/platform-[^/]*\.spec\.ts$/];
// And one on a home as a first run finds it -- no group, no actor, no model set (the harness's serve --empty) -- for the
// page's first run: FRESH_SPECS
const FRESH_SPECS = [/\/fresh-[^/]*\.spec\.ts$/];
// what every engine's page is: the same size, place and clock
const USE = {
  viewport: { width: 1300, height: 900 },
  deviceScaleFactor: 1,
  locale: "en-US",
  timezoneId: "UTC",
  trace: "retain-on-failure" as const,
};

export default defineConfig<object, { homeKind: HomeKind }>({
  testDir: "e2e",
  // (the specs; e2e/*.test.ts are unit tests of the specs' helpers, vitest's)
  testMatch: "**/*.spec.ts",
  // each worker its own platform and home: a file's tests spread over the workers too, each test on whichever home
  // its worker has (every test leaves the home as it found it: e2e/test.ts's checks after each)
  fullyParallel: true,
  workers: WORKERS,
  // what the platforms serve, built first (scripts/e2e-build.mjs) -- unless scripts/e2e.mjs built it (AG_E2E_BUILT)
  globalSetup: "./scripts/e2e-build.mjs",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ["list"],
    ...(process.env.CI ? [["html", { open: "never" }] as const] : []),
    // (as JSON too, where scripts/e2e.mjs says: what it sums up of each engine's run at the end)
    ...(process.env.AG_E2E_JSON ? [["json", { outputFile: process.env.AG_E2E_JSON }] as const] : []),
  ],
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.01, animations: "disabled", caret: "hide" } },
  // (the screenshots' names as before there were projects: Chromium's alone are kept)
  snapshotPathTemplate: "{snapshotDir}/{testFileDir}/{testFileName}-snapshots/{arg}{-snapshotSuffix}{ext}",
  projects: (
    [
      ["chromium", { ...devices["Desktop Chrome"], channel: process.env.PW_CHANNEL || undefined }, false],
      ["firefox", devices["Desktop Firefox"], true],
      ["webkit", devices["Desktop Safari"], true],
    ] as const
  ).flatMap(([engine, device, ignoreSnapshots]) => [
    {
      name: engine,
      testIgnore: [...BARE_SPECS, ...PLATFORM_SPECS, ...FRESH_SPECS],
      use: { ...device, ...USE, homeKind: "host" as const },
      outputDir: `test-results/${engine}`,
      ignoreSnapshots,
    },
    {
      name: `${engine}-bare`,
      testMatch: BARE_SPECS,
      use: { ...device, ...USE, homeKind: "bare" as const },
      outputDir: `test-results/${engine}-bare`,
      ignoreSnapshots: true,
    },
    {
      name: `${engine}-platform`,
      testMatch: PLATFORM_SPECS,
      use: { ...device, ...USE, homeKind: "platform" as const },
      outputDir: `test-results/${engine}-platform`,
      ignoreSnapshots: true,
    },
    {
      name: `${engine}-fresh`,
      testMatch: FRESH_SPECS,
      use: { ...device, ...USE, homeKind: "fresh" as const },
      outputDir: `test-results/${engine}-fresh`,
      ignoreSnapshots: true,
    },
  ]),
});

// What the browser tests' platforms serve and run, built once, before any worker starts its platform (e2e/platforms.ts):
// the page's build, the panel kit's and the shipped apps' panels (every agent pane is Chat's, apps/chat; Settings',
// apps/settings; every actor full screen the Monitor's, apps/monitor; the corner Notifications', apps/notifications;
// Manage groups Groups', apps/groups; a new tab's page the Launcher's, apps/launcher: each apps/*/panel,
// scripts/panels.mjs), the TypeScript backends -- the test app's (Memo's, which the test home installs:
// tests/node_apps.py), Chat's and the Monitor's -- and the platform (lighthouse/platform/dist/platform.mjs). scripts/e2e.mjs builds them and says so (AG_E2E_BUILT); a `playwright test` run
// alone has them built by this module's default export, the config's globalSetup.
import { spawnSync } from "node:child_process";
import path from "node:path";

const HERE = path.resolve(import.meta.dirname, ".."); // frontend/compositor

/** Everything built, in order. -> whether every step passed. */
export function buildForE2E() {
  const steps = [
    ["node_modules/vite/bin/vite.js", "build", "--logLevel", "warn"],
    ["../packages/kit/build.mjs"],
    ["scripts/panels.mjs"],
    ["../../tests/apps/memo/build.mjs"],
    ["../../apps/chat/backend/build.mjs"],
    ["../../apps/monitor/backend/build.mjs"],
    ["../../lighthouse/platform/build.mjs"],
  ];
  for (const step of steps)
    if (spawnSync(process.execPath, step, { cwd: HERE, stdio: "inherit" }).status !== 0) return false;
  return true;
}

/** The config's globalSetup: built, unless scripts/e2e.mjs has (AG_E2E_BUILT). */
export default function globalSetup() {
  if (!process.env.AG_E2E_BUILT && !buildForE2E()) throw new Error("the browser tests' build failed");
}

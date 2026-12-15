// The panels of the first party apps Lighthouse ships (apps/<name>/panel, each a package of the workspace: Vite), built
// into their dist/ -- what the browser tests' platforms serve them from, as build.mjs builds them with the page.
// Run by scripts/e2e.mjs once for every engine, and by playwright.config.ts's webServer when nothing built them.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const APPS = path.resolve(import.meta.dirname, "../../../apps");
for (const name of fs.existsSync(APPS) ? fs.readdirSync(APPS).sort() : []) {
  const panel = path.join(APPS, name, "panel");
  if (!fs.existsSync(path.join(panel, "package.json"))) continue;
  const vite = path.join(panel, "node_modules/vite/bin/vite.js");
  // its builds as its package's `build` says: its panel's, and (the Sidebar's) the one a snapshot carries, after it
  const script = JSON.parse(fs.readFileSync(path.join(panel, "package.json"), "utf8")).scripts?.build || "";
  for (const mode of [[], ...(/--mode snapshot/.test(script) ? [["--mode", "snapshot"]] : [])])
    if (
      spawnSync(process.execPath, [vite, "build", ...mode, "--logLevel", "warn"], { cwd: panel, stdio: "inherit" })
        .status !== 0
    )
      process.exit(1);
}

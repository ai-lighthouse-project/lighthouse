// Where what the platform serves is built (build.mjs's `places`), beside the platform in lighthouse/platform/: the page's
// build (static/: the page, its assets, the vendored scripts, the avatars, the icons, the web app manifest) and the panel
// kit's (panel_kit/); the apps Lighthouse ships (apps/ at the repository's root, the installer's SHIPPED -- a wheel's copy
// of it in lighthouse/platform/apps/), Lighthouse's index of apps to install (lighthouse/platform/index.toml), and the Python
// SDK's folder in a checkout (lighthouse/sdk: lighthouse_app's and lighthouse_interface's, what a Python the platform runs finds
// this Lighthouse's by). Found from this module's own place: the repository's root is the folder above it holding
// lighthouse/platform (the bundle in lighthouse/platform/dist/, a module of src/ under test) -- in a wheel, site-packages.
// And, in a checkout, the page built as the platform starts where it is missing or older than its source
// (`ensureBuilt`: build.mjs --ensure, a job of the supervisor the platform runs under).
import fs from "node:fs";
import path from "node:path";
import type { Jobs } from "../interfaces/services.ts";

export interface Built {
  root: string;
  /** the page's build */
  static: string;
  index: string;
  /** the panel kit's build */
  kit: string;
  /** the apps Lighthouse ships, first party */
  shipped: string;
  /** Lighthouse's index of apps to install (the installer's index.toml, shipped with the package) */
  appsIndex?: string;
  /** the folder this Lighthouse's lighthouse_app (the Python SDK) is in, in a checkout -- what a Python run by the platform
   * finds it by (PYTHONPATH) -- or null: a wheel's, installed beside Lighthouse */
  sdk?: string | null;
}

/** The repository's root: the nearest folder above `from` that holds lighthouse/platform. */
export function rootFrom(from: string): string {
  let at = path.resolve(from);
  for (;;) {
    if (fs.existsSync(path.join(at, "lighthouse", "platform"))) return at;
    const up = path.dirname(at);
    if (up === at) return path.resolve(from, "..", "..", "..");
    at = up;
  }
}

export function built(root: string): Built {
  const platform = path.join(root, "lighthouse", "platform");
  const STATIC = path.join(platform, "static");
  const installed = path.join(platform, "apps"); // (a wheel's copy of apps/)
  const sdk = path.join(root, "lighthouse", "sdk");
  return {
    root,
    static: STATIC,
    index: path.join(STATIC, "index.html"),
    kit: path.join(platform, "panel_kit"),
    shipped: fs.existsSync(installed) ? installed : path.join(root, "apps"),
    appsIndex: path.join(platform, "index.toml"),
    sdk: fs.existsSync(path.join(sdk, "lighthouse_app", "__init__.py")) ? sdk : null,
  };
}

/** seconds the page's build may take as the platform starts (the first: the workspace's packages installed too) */
export const BUILD_WAIT = 1800;

/** In a checkout (`root`), the page built where it is missing or older than its source (build.mjs --ensure, a job of
 * `jobs`: the supervisor's the platform runs under), said as the Python platform says it: each line it says, then the
 * steps' own output. Under no supervisor, not checked: said so. */
export async function ensureBuilt(root: string, jobs: Jobs, say: (line: string) => void): Promise<void> {
  const script = path.join(root, "build.mjs");
  if (!fs.existsSync(path.join(root, "pnpm-workspace.yaml")) || !fs.existsSync(script)) return;
  let got;
  try {
    got = await jobs.run([process.execPath, script, "--ensure"], { wait: BUILD_WAIT, cwd: root });
  } catch (err) {
    say(`lighthouse: the page's build not checked: ${(err as Error).message}`);
    return;
  }
  for (const line of got.stdout.split("\n")) if (line.trim()) say(`lighthouse: ${line.trim()}`);
  if (got.stderr) say(got.stderr.trimEnd());
  if (got.timedOut) say(`lighthouse: the page's build stopped after ${BUILD_WAIT} s`);
}

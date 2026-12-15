// The apps the desktop app's end-to-end tests run with. Lighthouse comes with no app (DESIGN.md, "Apps: plan" E): every
// platform of the tests reads no index of apps (GALAXIA_APPS_INDEX empty), so a home's first run installs nothing and
// nothing reaches GitHub; a spec that drives the Browser app finds it where GALAXIA_BROWSER_APP says -- a clone of
// github.com/ai-lighthouse-project/lighthouse-browser -- and one that types in Notes where GALAXIA_NOTES_APP says (a clone of
// github.com/ai-lighthouse-project/lighthouse-notes), installed for its platforms (GALAXIA_APPS_PATH), or is skipped, saying so.
import { mkdtempSync, symlinkSync } from "node:fs";
import os from "node:os";
import path from "node:path";

export const BROWSER_APP = process.env.GALAXIA_BROWSER_APP || "";
export const NO_BROWSER_APP =
  "set GALAXIA_BROWSER_APP to a clone of github.com/ai-lighthouse-project/lighthouse-browser: the Browser app these tests drive";
export const NOTES_APP = process.env.GALAXIA_NOTES_APP || "";
export const NO_NOTES_APP =
  "set GALAXIA_NOTES_APP to a clone of github.com/ai-lighthouse-project/lighthouse-notes: the Notes app this test types in";
/** The run watched (GALAXIA_E2E_FRONT=1): the app's windows shown and brought in front of the user's, as before
 * src/unseen.ts. A test of what only the OS's own focus shows runs then alone. */
export const FRONT = process.env.GALAXIA_E2E_FRONT === "1";
export const NOT_FRONT =
  "which page the Mac gives the keys to shows only with the app in front: run with GALAXIA_E2E_FRONT=1 to check it";
const CLONES = { browser: BROWSER_APP, notes: NOTES_APP };
type App = keyof typeof CLONES;

const folders = new Map<string, string>();
/** What a platform of the tests runs with: no index of apps; and the apps named installed (`true`: the Browser). And the
 * app out of the user's way (src/unseen.ts: never in front of the app they're in), unless the run sets
 * GALAXIA_E2E_FRONT=1 -- to watch it, its windows shown and brought in front as the user's clicks would. */
export function appsEnv(apps: boolean | App[] = []): Record<string, string> {
  const asked: App[] = apps === true ? ["browser"] : apps === false ? [] : apps;
  const named = asked.filter((a) => CLONES[a]);
  const out: Record<string, string> = {
    GALAXIA_APPS_INDEX: "",
    GALAXIA_DESKTOP_UNSEEN: FRONT ? "" : "1",
  };
  if (!named.length) return out;
  const key = named.join(",");
  if (!folders.has(key)) {
    const dir = mkdtempSync(path.join(os.tmpdir(), "galaxia-e2e-apps-"));
    for (const a of named) symlinkSync(path.resolve(CLONES[a]), path.join(dir, a));
    folders.set(key, dir);
  }
  out.GALAXIA_APPS_PATH = folders.get(key)!;
  return out;
}

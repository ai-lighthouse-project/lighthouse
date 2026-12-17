// SETTINGS, the first party app (apps/settings: ag's settings, the page's look, the app manager), as the page opens it
// -- from its logo's menu (Open Settings, Manage apps), a new tab's "Apps…", a home with no model set, an agent's request
// to install an app come in -- at a place in it, a link to it (`ag://settings/<where>`: its manifest's [[links]]): in
// its tab, the layout's (features/layout/settings-page.ts: the home's own instance, in no group, so a home with no group
// has it too). Its instance opened ahead as the logo's menu opens (no frame made). And what the page does as the apps
// installed change (appsChanged: the panels of those gone closed, the page's parts that read the home drawn again),
// Settings installing or uninstalling one or not. Opened unasked -- no model set, an agent's request -- only in the
// app's main window: a window of its own (step 29) was opened for something else, which it shows in front; "No model
// set" by its logo says it there too.
import { lighthouse } from "../../core/features";
import { home, layout } from "../layout/provide";
import { shell } from "../layout/shell";
import { SNAPSHOT } from "../../core/page/state";
import { chromeActs, useChrome } from "../../core/store/chrome";
import { frames } from "../../core/page/frames";
import { windowSpecHere } from "../../core/page/window";
import * as appHost from "./host";

/** The app's name. */
export const SETTINGS = "settings";

/** Settings opened at `where` (one of its link forms: "general", "model", "apps", "apps/<name>", "request/<id>"). Why
 * it can't be, said over the panes. */
export async function openSettings(where = "general"): Promise<void> {
  if (SNAPSHOT) return;
  shell.setAbout(false);
  await layout.showSettings(`ag://${SETTINGS}/${where}`).catch((e: Error) => layout.paneNote(e.message));
}

/** The apps installed read again: the panels of those gone closed (even held), the panes' buttons and the page's parts
 * that read the home drawn again. */
export async function appsChanged(): Promise<void> {
  await appHost.load();
  for (const p of frames.apps.filter((q) => !appHost.named(q.app.name))) layout.appClosed(p.instance.id);
  layout.topChanged();
  home.renderAgents();
}

// An agent's request to install, update or uninstall an app (the home's app_requests): Settings opened at it, once
const asked = new Set<string>();
/** A home taken (the page's, features/layout/seen.ts), its requests waiting: Settings opened at the first not handed to it
 * yet -- once the page has its apps (Settings among them: the page's first home can come before them). */
export function homeCame(requests: readonly { id: string }[]): void {
  if (SNAPSHOT || windowSpecHere) return; // (the main window's to open: module doc)
  const r = requests.find((x) => !asked.has(x.id));
  if (!r) return;
  asked.add(r.id);
  void appHost.loaded().then(() => openSettings(`request/${encodeURIComponent(r.id)}`));
}

// "No model set" -- in config.toml or for this platform (LIGHTHOUSE_LLM_MODEL): every Gatherer call fails until one is -- on the
// logo, read as the page starts and each time its menu opens or the page comes back in front (Settings, in a frame,
// may have set it); and, as the page starts with none, Settings opened at the model's box (a home with no group too).
let modelAsked = false;
async function modelFlag(first = false): Promise<void> {
  let s: { llm?: { model?: string }; env?: Record<string, string> } | null;
  try {
    s = (await lighthouse.system.config.read()) as typeof s;
  } catch {
    return;
  }
  if (!s) return; // (none read: nothing said)
  const unset = !(s.llm && s.llm.model) && !(s.env || {}).LIGHTHOUSE_LLM_MODEL;
  if (useChrome.getState().noModel !== unset) useChrome.setState({ noModel: unset }); // ("No model set": app/Live.tsx)
  if (first && unset && !modelAsked && !windowSpecHere) {
    // (a window of its own: not opened there, the main window's to open -- module doc)
    modelAsked = true;
    // once the page has its apps (Settings among them): a moment's wait at most (20 s)
    for (let n = 0; n < 80 && !appHost.named(SETTINGS); n++) await new Promise((r) => setTimeout(r, 250));
    void openSettings("model");
  }
}

/** Settings' instance opened ahead as the logo's menu opens -- where the reader opens Settings from -- so the press on
 * "Open Settings" asks the server nothing (no frame made: that waits for the press). */
function ahead(): void {
  if (appHost.named(SETTINGS)) void layout.settingsAhead();
}

/** What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded. */
export function start(): void {
  if (SNAPSHOT) return;
  useChrome.setState({ settings: true }); // (Open Settings and Manage apps shown in the logo's menu: app/About.tsx)
  chromeActs({ settings: (where) => void openSettings(where) });
  document.getElementById("about-btn")?.addEventListener("click", () => {
    ahead();
    void modelFlag();
  });
  window.addEventListener("focus", () => void modelFlag());
  void modelFlag(true);
}

// The page's side of what wants the reader -- which Notifications works out and says (apps/notifications: its pop-ups
// in the screen's corner, the computer's notification), from the home it follows itself:
//
//   - an app's notification opened (`openNotice`: the system tier's notify.open, Notifications' pop-up or a card's
//     click): the app's panel shown (selected, as its row's click does) and handed where it said (its
//     lighthouse.notices.onOpen);
//   - the settings' "Notifications": actors' pop-ups on or off, the computer's too or not -- Notifications' own
//     settings (its [[settings]] actors, system: the corner's app), set here as on the Apps page, the pick shown here as
//     this browser last made it (HEED_KEY) -- and, in a browser that has not given its leave for the computer's, a
//     button asking for it (Leave.tsx: the page's own leave, which notify.leave tells Notifications).
//
// An app's notification is listed until the reader looks at the app (features/layout/seen.ts: its panel shown, the page
// in front), the app clears it, or the reader dismisses it. What it asks of the page's home, the panes, the apps' host and
// the page's shell: their parts of the page's core (core/features/).
import { failure } from "@lighthouse/protocol";
import { lighthouse } from "../../core/features";
import { apps } from "../apps/provide";
import { home, layout } from "../layout/provide";
import { shell } from "../layout/shell";
import * as prefs from "../../core/prefs";
import { chromeActs, useChrome } from "../../core/store/chrome";
import { SNAPSHOT, state } from "../../core/page/state";
import { frames } from "../../core/page/frames";
import type { AppNotice } from "../../core/page/types";
import { drawLeave } from "./Leave";

/** The reader's choices: actors' pop-ups too, or apps' alone; the computer's notifications too, or the page's alone. */
interface Heed {
  actors: boolean;
  system: boolean;
}
const HEED_KEY = "ag-platform-notify";
/** Set once the choices this browser kept before Notifications was an app have been given it as its settings. */
const CARRIED_KEY = "ag-platform-notify-carried";
const heed = (() => {
  const v: Heed = { actors: true, system: true };
  const k = (prefs.json(HEED_KEY) || {}) as Record<string, unknown>;
  for (const n of Object.keys(v) as (keyof Heed)[]) if (typeof k[n] === "boolean") v[n] = k[n] as boolean;
  return v;
})();

/** One of an app's notifications open in the page's home (its id, or its key). */
function noticeOf(g: string, id: string, which: string): AppNotice | null {
  const group = state.home?.gatherers.find((x) => x.name === g);
  const open = ((group?.apps || {})[id]?.notices || []) as AppNotice[];
  return open.find((x) => x.id === which) || open.find((x) => x.key === which) || null;
}

/** An app's notification opened: the app's panel shown (selected, as its row's click does) and handed where it said. */
export async function openNotice(gname: string, id: string, n: AppNotice): Promise<void> {
  let o = layout.appInfo(gname, id);
  if (!o) {
    await layout.readApps(gname, true);
    o = layout.appInfo(gname, id);
  }
  if (!o) return layout.paneNote("That app is closed");
  await layout.selectApp(gname, o);
  const p = frames.apps.find((q) => q.instance.id === id);
  if (p) p.panel.intent("notice", { id: n.id, where: n.where === undefined ? null : n.where });
}
/** The notification `which` (its id, or its key) of instance `id` opened; refused (not_found) where the home has none
 * such open (the system tier's notify.open). */
export async function openNoticeOf(g: string, id: string, which: string): Promise<void> {
  const n = noticeOf(g, id, which);
  if (!n) throw failure("not_found", `${which}: no such notification open of ${id}`);
  await openNotice(g, id, n);
}

/** The choices given to Notifications (the corner's app) as its settings: true once it took them. */
async function giveHeed(): Promise<boolean> {
  const app = apps.inSlot("corner");
  if (!app) return false;
  try {
    await lighthouse.system.apps.choose(app.name, { settings: { actors: heed.actors, system: heed.system } });
    return true;
  } catch (e) {
    shell.setLive(`Not kept: ${(e as Error).message}`);
    return false;
  }
}
function setHeed(what: keyof Heed, on: boolean) {
  heed[what] = on;
  prefs.keep(HEED_KEY, heed);
  drawHeed();
  void giveHeed();
}
function drawHeed() {
  useChrome.setState({ heed: { actors: heed.actors, system: heed.system } }); // (its buttons pressed so: the App's)
  drawLeave(heed.system);
}

/** What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded. */
export function start(): void {
  if (SNAPSHOT) return;
  chromeActs({ heed: (what, on) => setHeed(what, on) });
  drawHeed();
  // the choices this browser made before Notifications was an app, given it once (the apps read first)
  if (prefs.json(HEED_KEY) && !prefs.text(CARRIED_KEY))
    void apps
      .load()
      .then(giveHeed)
      .then((done) => done && prefs.setText(CARRIED_KEY, "1"));
  window.addEventListener("focus", () => {
    if (state.home) home.markSeen(); // the page in front: what its panels show, seen
  });
}

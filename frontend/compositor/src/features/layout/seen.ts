// THE PAGE'S HOME TAKEN, and WHAT THE READER HAS SEEN (the core part `home`: core/features/home.ts) -- now that the list
// of actors is the Sidebar's (apps/sidebar, its frame following the home itself): each home the page reads or the stream
// sends taken into the page's state, its actors keyed, the tasks taken from whichever answer is newest; what the reader
// looks at in the page's panes and panels kept as seen, by the server.
import { lighthouse } from "../../core/features";
import { apps } from "../apps/provide";
import { appItem, key } from "../../core/model/keys";
import { newerTree } from "../../core/model/home-read";
import * as prefs from "../../core/prefs";
import { appsAtWork } from "./app-panels";
import { appsFollowHome, appsGone } from "./group-apps";
import { isAt, frames, renderAgents, snap, state } from "./common";
import { isAway, openActors } from "./open";
import { placeSlots } from "./slots";
import type { Actor, PageHome } from "./types";
import * as pageData from "./page-data";
import * as appOwnActors from "../apps/app-actors";
import * as settingsApp from "../apps/settings-app";

// ------------------------------------------------------------------ finished, not yet looked at
// When the reader last looked at each actor: its `last` (data.py: its latest activity, in the server's clock) at that
// moment. An actor that has stopped with activity after that is FINISHED: done, and not yet seen. Looking means having
// it open in a pane while the page is visible. Kept by the server (seen.py, `home.seen`: {gatherer: {channel: last}})
// so every platform on this home shows the same: at either address (localhost, 127.0.0.1 -- each a browser storage of
// its own), in any browser, after a restart. The page's copy takes the larger of the server's and its own looks, so a
// home read before a look was kept does not undo it. Before any platform on the home kept a look (`home.seen` null),
// every actor there is taken as seen -- as of this browser's own look, where it kept one before -- and handed to the
// server. A server from before `seen` (none in its home): kept in this browser, as it was.
const SEEN_KEY = "ag-platform-seen"; // where this browser kept them before
/** here: kept in this browser */
export const seen = { at: {} as Record<string, number>, here: false, handing: false, dropped: false };
function keptHere(): Record<string, number> {
  const v = prefs.json(SEEN_KEY);
  return v && typeof v === "object" ? (v as Record<string, number>) : {};
}
const dropHere = () => prefs.drop(SEEN_KEY);
/** Every actor of `home` taken as seen: as of `had`, where it has one (by its key); else as it is now (its `last`). */
export function everySeen(home: Pick<PageHome, "gatherers">, had: Record<string, number>): Record<string, number> {
  const at = { ...had };
  for (const g of home.gatherers) for (const a of g.agents) if (a.last && a.key && !at[a.key]) at[a.key] = a.last;
  return at;
}
function takeSeen(home: PageHome) {
  if (home.seen === undefined) {
    // a server from before `seen`
    if (!seen.here) {
      seen.here = true;
      seen.at = everySeen(home, keptHere());
    }
    return;
  }
  seen.here = false; // (one restarted since, the page kept open: handed over)
  for (const [g, chs] of Object.entries(home.seen || {}))
    for (const [c, last] of Object.entries(chs)) {
      const k = key(g, c);
      if (!(seen.at[k] >= last)) seen.at[k] = last;
    }
  if (home.seen === null && !seen.handing) {
    // none kept on the home yet
    seen.at = everySeen(home, { ...keptHere(), ...seen.at });
    const all = home.gatherers.flatMap((g) =>
      g.agents.filter((a) => seen.at[a.key!]).map((a) => [g.name, a.channel, seen.at[a.key!]] as const),
    );
    seen.handing = true;
    void tellSeen(all).then((kept) => {
      if (kept) dropHere();
      else seen.handing = false;
    });
  } else if (home.seen && !seen.dropped && !snap()) {
    seen.dropped = true;
    dropHere();
  }
}
type Look = readonly [string, string, number];
// Looks kept: by the server, or in this browser for a server from before `seen`. Whether they were.
async function tellSeen(looked: Look[]): Promise<boolean> {
  if (snap() || !looked.length) return false;
  if (seen.here) return prefs.keep(SEEN_KEY, seen.at);
  try {
    await lighthouse.system.home.seen(looked as unknown as unknown[]);
    return true;
  } catch (err) {
    pageData.setLive(`Not saved: ${(err as Error).message}`);
    return false;
  }
}
// The actors taken: each given its key and its words (an app's) once -- a home made from the stream's changes has the
// actors no change reached as the home before had them, taken already (core/store/home.ts).
const taken = new WeakSet<object>();
/** A home taken (the page's first read, then each the stream sends): each actor's key, the tasks from whichever answer
 * is newest, what the reader has seen of it (what the server kept: everything, before it kept any), the selected actor
 * while the page is visible. */
export function takeHome(home: PageHome): void {
  appsFollowHome(home); // an app moved with its task: in its new group, as its task is
  appsGone(home); // one closed since the last home (its app itself, another page): its group's apps read again
  if (state.home && !newerTree(home)) {
    home.nodes = state.home.nodes; // the tree the page has: read after this home was
    home.items = state.home.items;
  }
  for (const g of home.gatherers)
    for (const a of g.agents) {
      if (taken.has(a)) continue;
      taken.add(a);
      a.key = key(g.name, a.channel);
      if (a.last_user_message) {
        // an app's words: the user's -- and what in the app they are about
        a.asked_of = appOwnActors.appAskedOf(a.last_user_message, a);
        a.last_user_message = appOwnActors.appAsked(a, a.last_user_message) ?? null;
      }
    }
  if (state.selected) {
    // a codex session renamed to its thread (one from before `ag --channel`): followed there
    const [sg, sc] = state.selected;
    const g = home.gatherers.find((x) => x.name === sg);
    const moved =
      g && !g.agents.some((a) => a.channel === sc) && g.agents.find((a) => a.session && a.session.started_as === sc);
    if (moved) {
      state.selected = [g.name, moved.channel]; // (its pane's panel told: it follows its terminal there)
    }
  }
  takeSeen(home);
  state.home = home;
  markSeen();
  void appsAtWork(); // apps' panels told their agents' states; held while they work
  // an agent's asking to install an app, the reader's to approve: Settings opened at it (or, no model set, at that)
  settingsApp.homeCame(snap() ? [] : home.app_requests || []);
  appsMoved(); // an app installed or gone elsewhere: the apps read again
}
// The apps installed changed (home's `apps_version`, app_host.py's: one installed in the background by a new home's first
// run, or installed or uninstalled from elsewhere -- Settings, `ag apps`): read again -- the panels of those gone
// closed, the page's parts drawn again
let appsVersion: number | null | undefined;
function appsMoved() {
  const v = state.home!.apps_version;
  if (snap() || v === undefined || v === null) return;
  if (appsVersion !== undefined && appsVersion !== null && v !== appsVersion) {
    void settingsApp.appsChanged();
    void apps.load().then(() => placeSlots()); // (1.4: a slot's app found, or gone)
  }
  appsVersion = v;
}
/** An actor is looked at while it is open in a pane -- not this page's own, out of sight while a screen tab without it
 * shows (open.ts's isAway). An app is looked at as an actor is: its panel shown (not held out of sight) -- while the page
 * is in FRONT of the reader, not only visible, as what it notified them of is said on the computer until then
 * (Notifications: apps/notifications) -- its newest notification then seen (@lighthouse/ui/home's appStatusOf), kept as the
 * item "app:<its id>"; the page's parts drawn again for it. */
export function markSeen(): void {
  if (snap() || !state.home || document.visibilityState !== "visible") return;
  const looked: Look[] = [],
    away = isAway(); // this page's own actor, out of sight while a tab without it shows
  for (const [gname, c] of openActors()) {
    if (away && isAt(state.selected, gname, c)) continue;
    const g = state.home.gatherers.find((x) => x.name === gname);
    const a: Actor | undefined = g && g.agents.find((x) => x.channel === c);
    if (!a || !a.last || (seen.at[a.key!] || 0) >= a.last) continue;
    seen.at[a.key!] = a.last;
    looked.push([gname, c, a.last]);
  }
  let shown = false;
  for (const p of document.hasFocus() ? frames.apps : []) {
    const g = !p.held && state.home.gatherers.find((x) => x.name === p.instance.gatherer),
      got = g && (g.apps || {})[p.instance.id];
    if (!g || !got || !got.last) continue;
    const k = key(g.name, appItem(p.instance.id));
    if ((seen.at[k] || 0) >= got.last) continue;
    seen.at[k] = got.last;
    looked.push([g.name, appItem(p.instance.id), got.last]);
    shown = true;
  }
  void tellSeen(looked);
  if (shown) renderAgents();
}

/** What this module does as the page starts: the page back in sight, what it shows seen and drawn again. */
export function start(): void {
  document.addEventListener("visibilitychange", () => {
    if (state.home && document.visibilityState === "visible") {
      markSeen();
      renderAgents();
    }
  });
}

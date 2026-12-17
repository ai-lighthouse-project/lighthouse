// WHAT THE READER HAS SEEN, and each home as it is taken: an actor's status as the list says it, the looks kept by the
// server, the tasks taken from whichever answer is newest.
import { apps } from "../frame/features";
import { shown } from "../frame/shown";
import { appItem, key } from "@lighthouse/ui/home/keys";
import * as prefs from "../page/prefs";
import { appsFollowHome, appsFromHome, appsGone } from "./apps";
import { sys } from "./calls";
import { L, S, inPane, snap, type PageHome } from "./link";
import { CTX, renderAgents } from "./list";
import { everySeen } from "./seen-model";
import * as LS from "./status";
import type { Actor } from "./types";

// A session made here that never started -- no process of it now, none starting, nothing of it in its gatherer (no
// events, no calls): its × discards it (sessions.py's `discard`), so it is listed nowhere and nothing of it is kept.
// The panes showing it close (shownGone) -- this page's own out of sight already (its tab closed with it:
// task-acts.ts's closeActor), left so, no other actor brought into the tab in its place.
export const discardable = (a: Actor): boolean => LS.discardable(CTX, a);
// ------------------------------------------------------------------ finished, not yet looked at
// When the reader last looked at each actor: its `last` (data.py: its latest activity, in the server's
// clock) at that moment. An actor that has stopped with activity after that is FINISHED: done, and not yet
// seen. Looking means having it open in a pane while the page is visible. Kept by the server (seen.py,
// `home.seen`: {gatherer: {channel: last}}) so every platform on this home shows the same: at either address
// (localhost, 127.0.0.1 -- each a browser storage of its own), in any browser, after a restart. The page's
// copy takes the larger of the server's and its own looks, so a home read before a look was kept does not
// undo it. Before any platform on the home kept a look (`home.seen` null), every actor there is taken as
// seen -- as of this browser's own look, where it kept one before -- and handed to the server. A server from
// before `seen` (none in its home): kept in this browser, as it was.
const SEEN_KEY = "ag-platform-seen"; // where this browser kept them before
/** here: kept in this browser */
export const seen = { at: {} as Record<string, number>, here: false, handing: false, dropped: false };
function keptHere(): Record<string, number> {
  const v = prefs.json(SEEN_KEY);
  return v && typeof v === "object" ? (v as Record<string, number>) : {};
}
const dropHere = () => prefs.drop(SEEN_KEY);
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
  } else if (home.seen && !seen.dropped && !snap() && !inPane()) {
    seen.dropped = true;
    dropHere();
  }
}
type Look = readonly [string, string, number];
// Looks kept: by the server, or in this browser for a server from before `seen`. Whether they were.
async function tellSeen(looked: Look[]): Promise<boolean> {
  if (snap() || inPane() || !looked.length) return false;
  if (seen.here) return prefs.keep(SEEN_KEY, seen.at);
  try {
    await sys().home.seen(looked as unknown as unknown[]);
    return true;
  } catch (err) {
    L.data.setLive(`Not saved: ${(err as Error).message}`);
    return false;
  }
}
// Homes taken so far: the first, then each the stream sends. What an action of the reader's changes in the home -- a
// gatherer hidden or named, an actor saved, a folder -- shows at once, then the server's answer (every choice of its
// kind, as kept after it) takes its place; but not where a home came while it was asked (`homeSince(asked)`, `asked`:
// `homesTaken` as it was sent). That home was read after the action's change, so has it, and maybe another made since
// (by the gatherer agent, another page) that the answer, read before, would undo till something else changed -- the
// stream sends a home only when it differs from the last it sent; or before it, and the stream sends the next once
// the change is rung.
export let homesTaken = 0;
export const homeSince = (asked: number): boolean => homesTaken !== asked;
// THE LIST'S TREE (`nodes`, `items`: its folders, groups and tasks, and where each item is) comes in a home, in a
// group's apps' list and in a change's answer, each read on the server at its `now`: one read before the tree the page
// has (`treeRead`, the server's clock) not taken -- a home read before a change can come after the change's own answer.
let treeRead = 0;
/** A change's or the apps' list's answer ({nodes, items, now}): its tree taken, unless the page's is newer -> whether
 * it was. */
export function takeTree(got: unknown): boolean {
  const g = (got || {}) as { nodes?: PageHome["nodes"]; items?: PageHome["items"]; now?: number };
  const home = S().home;
  if (!home || !Array.isArray(g.nodes) || (g.now || 0) < treeRead) return false;
  treeRead = g.now || 0;
  home.nodes = g.nodes;
  home.items = g.items || {};
  return true;
}
// The actors taken: each given its key and its words (an app's) once -- a home made from the stream's changes has the
// actors no change reached as the home before had them, taken already (core/store/home.ts).
const taken = new WeakSet<object>();
// Each actor's key, and what the reader has seen of a new home: what the server kept (everything, before
// it kept any); the selected actor, while the page is visible.
export function takeHome(home: PageHome): void {
  const state = S();
  homesTaken++;
  // each group's apps as the home has them (one read since kept); of a home without them, one opened or closed since the
  // last home (its app itself, another page) read at once: its row there, or gone
  if (!appsFromHome(home)) appsGone(home);
  appsFollowHome(home); // an app moved with its task: in its new group, as its task is --
  //                       before anything draws the list for this home
  if (state.home && (home.now || 0) < treeRead) {
    home.nodes = state.home.nodes; // the tree the page has: read after this home was
    home.items = state.home.items;
  } else treeRead = home.now || 0;
  for (const g of home.gatherers)
    for (const a of g.agents) {
      if (taken.has(a)) continue;
      taken.add(a);
      a.key = key(g.name, a.channel);
      if (a.last_user_message) {
        // an app's words: the user's -- and what in the app they are about
        (a as Actor & { asked_of?: unknown }).asked_of = L.appActors.appAskedOf(a.last_user_message, a);
        a.last_user_message = L.appActors.appAsked(a, a.last_user_message) ?? null;
      }
    }
  if (state.selected) {
    // a codex session renamed to its thread (one from before `ag --channel`): followed there
    const [sg, sc] = state.selected;
    const g = home.gatherers.find((x) => x.name === sg);
    const moved =
      g && !g.agents.some((a) => a.channel === sc) && g.agents.find((a) => a.session && a.session.started_as === sc);
    if (moved) state.selected = [g.name, moved.channel];
  }
  takeSeen(home);
  L.notify.dropGone(home); // apps' notifications dismissed here, not yet by the server
  state.home = home;
  markSeen();
  // an agent's asking to install an app, the reader's to approve: Settings opened at it (or, no model set, at that)
  appsMoved(); // an app installed or gone elsewhere: the apps read again
}
// The apps installed changed (home's `apps_version`, app_host.py's: one installed in the background by a new home's first
// run, or installed or uninstalled from elsewhere -- Settings, `lighthouse apps`): read again -- the panels of those gone
// closed, the list drawn again
let appsVersion: number | null | undefined;
function appsMoved() {
  const v = S().home!.apps_version;
  if (snap() || inPane() || v === undefined || v === null) return;
  if (appsVersion !== undefined && appsVersion !== null && v !== appsVersion) {
    void apps.load(); // (their manifests: names, marks)
  }
  appsVersion = v;
}
const APP_PREFIX = appItem(""); // (an app's item: "app:<its id>")
// An actor is looked at while it is open in a pane -- not this page's own, out of sight while a screen tab without it
// shows (features/layout/open.ts's isAway). An app is looked at as an actor is: its panel shown (not held out of sight)
// -- while the page is in FRONT of the reader, not only visible, as what it notified them of is said on the computer
// until then (Notifications: apps/notifications) -- its newest notification then seen (status.ts's appStatusOf), kept
// as the item "app:<its id>"; the list drawn again for it.
export function markSeen(): void {
  const state = S();
  if (snap() || inPane() || !state.home || document.visibilityState !== "visible") return;
  const looked: Look[] = [],
    away = L.panes.isAway(); // this page's own actor, out of sight while a tab without it shows
  for (const [gname, c] of L.panes.openActors()) {
    if (away && L.panes.isAt(state.selected, gname, c)) continue;
    const g = state.home.gatherers.find((x) => x.name === gname);
    const a = g && g.agents.find((x) => x.channel === c);
    if (!a || !a.last || (seen.at[a.key!] || 0) >= a.last) continue;
    seen.at[a.key!] = a.last;
    looked.push([gname, c, a.last]);
  }
  let apps = false;
  // (the page in front -- in sight and in focus, any of its frames -- as the page says it: this frame's own focus is
  // not the page's); its apps' panels in sight as the page says what it shows (layout.watch's `shown`: "app:<id>",
  // a panel held out of sight not among them). Seen here at once, as the page sees them too: the server rings no
  // stream for a look (api/home.py's /api/seen), so this list would have it only with its next home, up to its
  // stream's KEEPALIVE on.
  for (const it of shown.front ? shown.shown : []) {
    if (!it.item.startsWith(APP_PREFIX)) continue;
    const id = it.item.slice(APP_PREFIX.length);
    const g = state.home.gatherers.find((x) => x.name === it.group),
      got = g && (g.apps || {})[id];
    if (!g || !got || !got.last) continue;
    const k = LS.appKey(g.name, id);
    if ((seen.at[k] || 0) >= got.last) continue;
    seen.at[k] = got.last;
    looked.push([g.name, appItem(id), got.last]);
    apps = true;
  }
  void tellSeen(looked);
  if (apps) renderAgents();
}
// What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded.
export function start(): void {
  document.addEventListener("visibilitychange", () => {
    if (S().home && document.visibilityState === "visible") {
      markSeen();
      renderAgents();
    }
  });
}

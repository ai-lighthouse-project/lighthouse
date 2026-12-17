// THE LIST OF ACTORS (aside#agents): the reader's choices -- what is folded, hidden, named, saved, selected -- what the
// list's view-model reads of them (listView), and the list drawn by React from it (renderAgents: model.ts's buildList,
// mount.tsx's drawList, with what it calls of the page, list-host.ts's LIST_HOST). What the old page's modules import of
// the list they import from here, as they did: the list's derivations bound to the page's home (CTX), and what the
// list's other modules do.
import { withMark } from "@lighthouse/ui/home/list";
import { contributions } from "../frame/features";
import * as prefs from "../page/prefs";
import { readApps, gathererApps } from "./apps";
import { followAppPins, rememberOpenApps } from "./app-pins";
import { as, sys } from "./calls";
import { cardDraw, cardsDrawn, hover } from "./hover-card";
import { markDragged } from "./drag";
import { carryOver } from "./carry-over";
import { askRefocus, folderBox, folderClosing, foldersOpen, setFolderClosing } from "./folders";
import { L, S, inPane, snap, type PageHome } from "./link";
import { LIST_HOST } from "./list-host";
import { buildList } from "./model";
import { drawTotals, renderFolded } from "./modes";
import { listPlaces, slideList } from "./slide";
import { appPanels } from "../frame/shown";
import { drawList } from "./mount";
import { endRename, nameBox } from "./naming";
import { drawPickBar } from "./pick-bar";
import { homeSince, homesTaken, seen, takeTree } from "./seen";
import * as LG from "./groups";
import * as LS from "./status";
import type { ListView } from "./rows";
import type { Actor, Gatherer, ListCtx } from "./types";

// What the list's derivations read besides their arguments (types.ts's ListCtx): the home, and what the page knows of it
// -- each read when asked, so the same object serves every draw
export const CTX: ListCtx = {
  get home() {
    return S().home!;
  },
  get snapshot() {
    return snap();
  },
  now: () => Date.now() / 1000,
  get seenAt() {
    return seen.at;
  },
  opened: (a) => !!a.key && L.panes.openedActor(a.key), // (a pane's Chat saw its harness open a turn ag has not stored)
  apps: (gname) => gathererApps(gname),
};
const setOf = <T>(k: string) => new Set<T>((prefs.list(k) as T[] | null) || []);

// ------------------------------------------------------------------ the reader's choices
// Closed actors (their process gone), and those saved for later, are each folded away under a line ("N closed",
// "N saved"), unless the reader opened that box's (a folder's, the list's top), kept in this browser. A selected one
// stays in view.
export const FOLD_KEYS = {
  Closed: "ag-platform-closed-shown",
  Saved: "ag-platform-saved-shown",
} as const;
type Fold = keyof typeof FOLD_KEYS;
export const foldOpen = Object.fromEntries(
  Object.entries(FOLD_KEYS).map(([group, k]) => [group, setOf<string>(k)]),
) as Record<Fold, Set<string>>;
export function toggleFold(group: string, name: string): void {
  const open = foldOpen[group as Fold];
  if (open.has(name)) open.delete(name);
  else open.add(name);
  if (group === "Closed") closedPages.delete(name); // (opened again: its newest only, as at first)
  prefs.keep(FOLD_KEYS[group as Fold], [...open]);
  renderAgents();
}
const AGENTS_FOLDED_KEY = "ag-platform-agents-folded";
export let agentsFolded = prefs.json(AGENTS_FOLDED_KEY) === true;
export function toggleAgents(): void {
  agentsFolded = !agentsFolded;
  prefs.keep(AGENTS_FOLDED_KEY, agentsFolded);
  renderAgents();
}
// Each closed line's Show more pressed, so many times since it was opened (rows.ts's closedListed), by its box's key: in
// this page only -- a reload lists each line's newest again.
const closedPages = new Map<string, number>();
export function foldMore(name: string): void {
  closedPages.set(name, (closedPages.get(name) ?? 0) + 1);
  renderAgents();
}
// The actor shown when none is chosen: the newest not closed, else the newest.
export const firstAgent = (g: Gatherer): Actor | undefined =>
  g.agents.find((a) => a.status !== "closed") || g.agents[0];
// HIDDEN folders, kept by the server (their node's mark, tree.hide) so every platform on this home hides the same ones:
// out of the list, each in its line of hidden folders at its end, shown again from there (step 35: a group is hidden
// no more -- the folder its box became keeps its mark).
async function keepChoice(node: string, choice: string) {
  const home = S().home!,
    before = home.nodes;
  Object.assign(home, withMark(home, node, choice)); // marked at once, as the server will
  if (snap()) return; // a snapshot has no server: this page only
  const asked = homesTaken; // its answer kept unless a home came meanwhile (seen.ts's takeHome)
  try {
    const got = await sys().tree.hide(node, choice);
    if (!homeSince(asked)) takeTree(got);
  } catch (err) {
    undone(asked, { nodes: before });
    L.data.setLive(`Not saved: ${(err as Error).message}`);
  }
}
// A change the page made at once, as the reader asked, taken back when the server refused it -- unless a home came
// since, which has what the server keeps (the stream sends a home only when it changed: without this, the page would
// show the change till something else did)
export function undone(asked: number, was: Partial<PageHome>): void {
  if (homeSince(asked)) return;
  Object.assign(S().home!, was);
  L.data.redrawList();
}
// The reader's title for a group (the home's `title`), shown in place of its name -- set in Manage groups (Groups).
export const titleOf = (g: Gatherer): string => LG.titleOf(g);
/** Folder `id` hidden, or shown again. */
export async function setHidden(id: number, hide: boolean): Promise<void> {
  const kept = keepChoice(`folder:${id}`, hide ? "hidden" : "");
  renderAgents();
  await kept;
  L.data.redrawList();
}
// Actors saved for later, kept by the server (saved.py, `home.saved`: {gatherer: {channel: when}}) so every platform
// on this home shows the same. One saved is listed in its folder's saved line once it is closed, not with the closed
// ones; while open it is listed by its status (idle among the idle), its bookmark filled. It keeps its gatherer from
// being hidden for having had nothing for a week (status.ts's savedAs).
export const savedAs = (gname: string, a: Actor): string | null => LS.savedAs(CTX, gname, a);
export async function setSaved(gname: string, a: Actor, save: boolean): Promise<void> {
  const home = S().home!;
  const channel = savedAs(gname, a) || a.channel,
    before = home.saved;
  const kept = { ...((home.saved || {})[gname] || {}) };
  if (save) kept[channel] = new Date().toISOString();
  else delete kept[channel];
  home.saved = { ...(home.saved || {}), [gname]: kept };
  renderAgents();
  if (snap()) return; // a snapshot has no server: this page only
  const asked = homesTaken;
  try {
    const got = as<PageHome["saved"]>(await sys().agents.save(gname, channel, save));
    if (!homeSince(asked)) S().home!.saved = got;
  } catch (err) {
    undone(asked, { saved: before });
    L.data.setLive(`Not saved: ${(err as Error).message}`);
  }
  L.data.redrawList();
}
// SELECTING several actors of one gatherer, to move them at once (or save, or close them): Shift+click adds an actor to
// the selection, or takes it out (⌘/Ctrl+click opens one beside the one shown). One selected is only tinted; from two,
// each has a check on its avatar, and a bar under the list (pick-bar.tsx) offers Move to…, Save, Close. Dragging a
// selected actor drags them all. A selection is of one gatherer, as actors never leave theirs; Esc, or ✕, clears it.
export const picks = { g: null as string | null, cs: new Set<string>() };
export const picked = (g: Gatherer, a: Actor): boolean => picks.g === g.name && picks.cs.has(a.channel);
export function togglePick(g: Gatherer, a: Actor): void {
  if (picks.g !== g.name) {
    picks.g = g.name;
    picks.cs = new Set();
  }
  if (picks.cs.has(a.channel)) picks.cs.delete(a.channel);
  else picks.cs.add(a.channel);
  if (!picks.cs.size) picks.g = null;
  renderAgents();
}
export function clearPicks(draw = true): void {
  if (!picks.g) return;
  picks.g = null;
  picks.cs = new Set();
  if (draw) renderAgents();
}
// [its gatherer, the actors selected] as the home has them now (one gone since: left out)
export function pickedActors(): [Gatherer | null, Actor[]] {
  const g = picks.g ? S().home!.gatherers.find((x) => x.name === picks.g) : null;
  return g ? [g, g.agents.filter((a) => picks.cs.has(a.channel) && !LS.isCoordinator(a))] : [null, []];
}
// The reader's choices, and what is shown, as the list's view-model reads them (rows.ts's ListView)
export function listView(): ListView {
  const state = S();
  const adding = state.adding as { folder?: number | null } | null;
  return {
    foldOpen,
    closedPages,
    foldersOpen,
    picks,
    renaming: (state.renaming as ListView["renaming"]) || null,
    folderEdit: (state.folderEdit as ListView["folderEdit"]) || null,
    folderClosing,
    adding: adding ? { folder: adding.folder ?? null } : null,
    open: L.panes.openActors(),
    focused: L.panes.focusedActor() || null,
    selected: state.selected || null,
    away: L.panes.isAway(),
    appSelected: L.panes.appSelected(),
    appsOnly: L.panes.appsOnlyKey(),
    selectedTask: L.panes.selectedTask(),
    appPanels: appPanels(),
    tab: tabAt,
    agentsFolded,
  };
}
// Where a row's task is OPEN (features/layout/show.ts's screen tabs): its tab's number, for a screen reader only
// (list.css) -- a boxed number by a face read as an unread count, and the row's bar already says it is open; the hover
// card says which tab (CardParts.tsx's TabLine). None, open nowhere: a click opens it in a tab of its own, and it can be
// dragged onto the work area.
export const tabAt = (k: string | null): { n: number; here: boolean } | null =>
  k && L.panes.workPlacer && !snap() ? L.panes.workPlacer.tabs.where(k) : null;

// THE LIST, drawn by React (AgentList.tsx) from its view-model: each node where the model puts it, by its key, so a row
// stays the same element from one draw to the next -- a row in focus, hovered or dragged stays so as the list is drawn
// again. What a press on it does, and what of it the page still builds (its start buttons and menus), it asks of the
// page (list-host.ts's LIST_HOST).
export function renderAgents(): void {
  if (inPane()) return; // a frame has no list: the page around it has
  carryOver(S().home!); // (step 35: what this browser kept by group, once)
  L.data.drawn.agents = L.data.listSignature(); // what render() compares a home's with
  if (!snap()) rememberOpenApps();
  const model = buildList(CTX, listView());
  // the apps its actors are attached to: the home's (seen.ts's takeHome) -- of a home without them, read as it is drawn
  if (!S().home!.instances) for (const g of model.visible) void readApps(g.name);
  renderFolded();
  drawTotals(model.totals); // in the top bar, whatever shape the list is in
  const aside = document.getElementById("agents")!;
  const was = listPlaces(aside);
  drawList(aside, model, LIST_HOST); // (mount.tsx: drawn by now)
  cardsDrawn(); // (a pointer at rest over it: no card for what is under it now, till it moves)
  slideList(aside, was);
  if (hover.from === "agents") cardDraw(); // its card, said again from the new data
  nameBox.dropIfGone(); // its row folded away
  folderBox.dropIfGone(); // folded away
  if (folderClosing && folderClosing.from === "list" && !document.querySelector("#agents .f-ask"))
    setFolderClosing(null); // folded away
  askRefocus();
  markDragged(); // drawn again mid-drag: what is dragged, still shown as it
  drawPickBar();
}
// What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded.
export function start(): void {
  document.addEventListener("keydown", (ev) => {
    const t = ev.target as Element | null;
    if (ev.key !== "Escape" || !picks.g || L.panes.rowPop.el || ev.defaultPrevented) return;
    if (t && t.closest && t.closest("input, textarea, [contenteditable], .xterm")) return;
    clearPicks();
  });
  document.addEventListener(
    "pointerdown",
    (ev) => {
      // a press anywhere but in the name's box: named as typed
      if (S().renaming && ev.target !== nameBox.input) void endRename(true);
    },
    true,
  );
  // (1.4) what apps add to its rows -- their menus' commands, their badges -- drawn anew as it changes
  if (!snap()) {
    followAppPins();
    contributions.onChange(() => S().home && renderAgents());
  }
}

// What the old page's modules import of the list: its derivations bound to the page's home, and the other modules' own
export { appFace, appMarkOf, crewFace, plainFace } from "./faces";
export { envelope } from "@lighthouse/ui/envelope";
export { appInfo, appsKnown, gathererApps, readApps } from "./apps";
export { listDrag } from "./drag";
export {
  actorsWithin,
  aimStart,
  byName,
  fileStarted,
  folderById,
  folderPost,
  kidFolders,
  openUp,
  shownClosed,
  startIn,
  within,
} from "./folders";
export { endRename } from "./naming";
export { APP_ITEM, appItem, isAppItem, openTask, selectApp, showItemsTask } from "./task-acts";
export { actorTitle, actorOf, appShown, appTitle } from "./tasks";
export { appKey, isCoordinator } from "./status";
export { groupCrew } from "./groups";
export const crewAt = (node: string, g: Gatherer | null = null) => LG.crewAt(CTX, node, g);
export const crewPlace = (node: string): string => LG.crewPlace(CTX, node);
export {
  taskActors,
  taskApps,
  taskById,
  taskLead,
  taskMembers,
  taskName,
  taskOf,
  appTaskOf,
  appStatusOf,
} from "./bound";

// THE WORK AREA PLACED: the panels shown, as the work area arranges them (work.ts): each task shown a block of its own,
// side by side, laid out as the reader arranged it (kept per task in this browser) -- at first its apps' panels side by
// side above its actors' panes side by side -- the chat minimized under the apps only as tall as their message boxes; a
// task of apps only shown, its apps alone. A pane's head (or its Chat bar's grip, the head put there) or an app's
// panel's head dragged moves it beside another panel of its task, or into its place; right-clicked, a menu does
// (moves.ts). None placed at a phone's width: the stylesheet lays them out, one under another. And what the work area
// asks of the page: what a block is called, its faces and what is in it, a task's states for its screen tab, a task
// dropped from the list.
import { plural } from "@lighthouse/ui/format";
import { contributions } from "../contributions/provide";
import { parse as parseKey, taskNumber } from "../../core/model/keys";
import { appMinimized, sweepKept } from "./app-panels";
import { clearWork, closeTaskHere, enterTasks, openTaskBeside, openTaskHereBeside, showTaskItems } from "./enter";
import { NARROW } from "./heads";
import { closeTabItems } from "./lifecycle";
import { gathererNamed, renderAgents, snap, state, statusOf } from "./common";
import * as model from "../../core/model/layout";
import { carriedRow } from "./moves";
import { drawNewTab } from "./new-tab";
import { isAway, keyNow, selectedTask, shownPanels, taskKey, tasksLaidOut } from "./open";
import { offeredMenu } from "./popups";
import { canOpenWindows, openTabInWindow, tabWindows } from "./windows";
import { rememberTask, taskLayout } from "./remember";
import { sweepHeldPanes } from "./render";
import * as store from "../../core/store/layout";
import { paneMinimized } from "./top";
import type { Actor, AppItem } from "./types";
import { work as workLayout, type Old, type Work } from "./work";
import * as H from "./home";
import * as I from "./items";
import * as dom from "../../core/page/dom";
import * as harness from "../../core/page/harness";
import * as avatar from "../../core/page/avatar";

/** The work area's placer (work.ts), once the page has started placing (startPlacing). */
export let workPlacer: Work | null = null;
import { showPlacedPanel } from "./place";

let placedFor = "";
const shownSig = () => JSON.stringify([isAway(), shownPanels().map((s) => [s.key, s.item])]);
/** The work area placed (a failure placing it breaks nothing that called it -- a panel being opened, the panels kept being
 * restored: thrown again on its own). */
export function placeWork(): void {
  if (!workPlacer) return;
  try {
    placedFor = shownSig();
    workPlacer.place();
    if (NARROW.matches) for (const panel of shownPanels()) showPlacedPanel(panel.node);
  } catch (e) {
    setTimeout(() => {
      throw e;
    }, 0);
  }
  noteOpen();
}
// the items open as placed, by task, kept in the store (core/model/layout.ts's noteOpen): what a task held, read after it changes
// (remember.ts's keysNow)
function noteOpen(): void {
  if (!state.home) return;
  const byTask: Record<string, string[]> = {},
    shown = shownPanels();
  for (const s of shown) if (s.key) (byTask[s.key] = byTask[s.key] || []).push(s.item);
  store.update(
    model.noteOpen,
    byTask,
    shown.map((s) => s.item),
  );
}
/** Placed again only if what it shows changed since (an actor shown in this page's own pane, one put in a task): each
 * draw. */
export function placeIfShown(): void {
  if (workPlacer && shownSig() !== placedFor) placeWork();
}
/** The work area placed from now on, once, as the page starts. */
export function startPlacing(): void {
  if (snap() || workPlacer) return;
  const work = document.querySelector<HTMLElement>(".work")!;
  workPlacer = workLayout(work, {
    shown: shownPanels,
    narrow: () => NARROW.matches,
    old: (k) => taskLayout(k) as Old | null,
    known: () => !!state.home,
    label: blockName,
    open: openDropped,
    minChanged: panelMinimized,
    focus: selectedTask,
    enter: enterTasks,
    status: taskStates,
    showItems: showTaskItems,
    lead: taskLeadOf,
    canon: keyNow,
    clear: clearWork,
    remember: (keys) => {
      for (const k of keys) if (tasksLaidOut.has(k)) rememberTask(k);
    },
    faces: blockFaces,
    about: blockAbout,
    look: cellLook,
    closeTask: closeTaskHere,
    closeTabItems,
    openBeside: openTaskHereBeside,
    listed: () => {
      sweepKept();
      sweepHeldPanes(); // (the panes beside held for a tab, as its apps' panels)
      if (state.home) renderAgents();
    },
    blank: drawNewTab, // a tab showing nothing: its new-tab page (new-tab.ts)
  });
  workPlacer.tabs.menu = tabMenu; // (1.4: a tab's menu, what apps offer there)
  workPlacer.tabs.windows = tabWindows; // (29.2: a tab dragged out of the window, into a window of its own)
  NARROW.addEventListener("change", placeWork);
  // a task's row dragged from the list over the work area (the Sidebar's, carried over the page: moves.ts's carriedRow):
  // one open in no tab, opened beside the tasks shown, on the side of the one it is dropped on
  work.addEventListener("dragenter", () => {
    const drag = carriedRow();
    const k = drag && !drag.offered ? draggedTask() : null;
    if (k && drag && workPlacer!.offer(k)) drag.offered = true;
  });
  // any drag of the page's (a row of the list, a tab, a task's strip): the work area's frames shielded from it
  // (place.css), so the work area has it over them too -- a frame's document would take its events, and an agent's
  // pane is all Chat's frame -- till it ends, or the pointer moves after it (an end its source never heard: the source
  // gone meanwhile) -- put up a moment after it starts, as a move's cover is (move.ts: a page changed under a drag as it
  // starts can end it)
  let drags = 0; // (the drags begun: a shield put up for the latest alone)
  const dragging = (on: boolean) => {
    const now = ++drags;
    if (on) setTimeout(() => drags === now && (work.dataset.dragging = ""), 0);
    else if ("dragging" in work.dataset) delete work.dataset.dragging;
  };
  document.addEventListener("dragstart", () => dragging(true), true);
  for (const type of ["dragend", "drop"]) document.addEventListener(type, () => dragging(false), true);
  document.addEventListener("pointermove", () => "dragging" in work.dataset && dragging(false), true);
  placeWork();
}
/** (1.4) What a tab holds, as a command picked on it is given it: its tasks' actors and apps' panels. */
export function tabTarget(tab: string, tasks: string[]): { tab: string; actors: unknown[]; panels: unknown[] } {
  const actors: { channel: string; group: string }[] = [],
    panels: { app: string; instance: string; group: string }[] = [];
  for (const k of tasks) {
    const { group: g, id } = parseKey(k),
      gg = gathererNamed(g);
    if (!gg || id === undefined) continue;
    const n = taskNumber(id);
    if (n !== null) {
      for (const a of H.taskMembers(gg, n)) actors.push({ channel: a.channel, group: g });
      for (const o of H.taskApps(gg, n)) panels.push({ app: o.app.name, instance: o.id, group: g });
    } else if (H.isAppItem(id)) {
      const o = H.appInfo(g, id.slice(H.APP_ITEM.length));
      if (o) panels.push({ app: o.app.name, instance: o.id, group: g });
    } else actors.push({ channel: id, group: g });
  }
  return { tab, actors, panels };
}
/** (1.4) A tab right-clicked: what apps offer in its menu (the contribution point "tab"), if any. */
function tabMenu(tab: string, tasks: string[], el: HTMLElement): boolean {
  if (snap()) return false;
  const target = tabTarget(tab, tasks);
  const items = contributions.at(
    "tab",
    () => ({ actors: target.actors.length, panels: target.panels.length }),
    target as unknown as Record<string, unknown>,
  );
  // (29.2) in the desktop app, a tab of tasks in a window of its own
  const own = tasks.length > 0 && canOpenWindows();
  if (!items.length && !own) return false;
  const mark = dom.el("span", { class: "lay-mark", "aria-hidden": "true", text: "⧉" });
  offeredMenu(
    `tab:${tab}`,
    el,
    "This tab",
    items,
    own ? [{ mark, text: "Open in new window", run: () => void openTabInWindow(tab) }] : [],
  );
  return true;
}
/** A panel minimized now, or shown whole again (or able to be, or no longer): an app's panel, or an actor's pane, drawn
 * so. */
function panelMinimized(node: HTMLElement): void {
  if (!appMinimized(node)) paneMinimized(node);
}
/** A panel closed by the reader (its ×): out of its task's tab shown, if the task has tabs. */
export function workClosed(node: HTMLElement | null | undefined): void {
  if (workPlacer && node) workPlacer.closed(node);
}

/** What a block of the work area is called on its strip (shown while there are others): its task's name, an actor's (the
 * coordinator agent's, unnamed: what it is), an app's; none for a pane of no task. */
function blockName(k: string): string {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g);
  if (k.startsWith("\u0002")) return "";
  if (!gg || id === undefined) return "";
  const n = taskNumber(id);
  if (n !== null) {
    const t = H.taskById(n);
    return t ? H.taskName(gg, t) : "A task";
  }
  if (H.isAppItem(id)) {
    const o = H.appInfo(g, id.slice(H.APP_ITEM.length));
    return o ? H.appShown(o) : "An app";
  }
  const a = gg.agents.find((x) => x.channel === id);
  if (!a) return id;
  if (H.isCoordinator(a) && !a.name?.text) return a.over ? `${H.crewPlace(a.over)} coordinator` : H.CREW_GROUP;
  return H.actorTitle(a);
}
/** A block's faces, on its card's head: its task's actors' (three at most) and its apps' marks -- an actor's, an app's,
 * alone. */
function blockFaces(k: string): HTMLElement[] {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g),
    el = dom.el;
  if (!gg || id === undefined) return [];
  const face = (a: Actor) => {
    const src = snap() ? null : avatar.avatarSrc(a);
    return src
      ? el("img", {
          class: "lay-face" + (avatar.frameOf(a) === "hexagon" ? " hexa" : ""),
          src,
          alt: "",
          draggable: "false",
        })
      : el("span", { class: "lay-face" }, harness.harnessLogo(a.harness));
  };
  const mark = (o: AppItem) => el("span", { class: "lay-face app" }, H.appMarkOf(o));
  const n = taskNumber(id);
  if (n !== null) {
    const actors = H.taskActors(gg, n);
    return [...actors.slice(0, 3).map(face), ...(actors.length ? [] : H.taskApps(gg, n).slice(0, 1).map(mark))];
  }
  if (H.isAppItem(id)) {
    const o = H.appInfo(g, id.slice(H.APP_ITEM.length));
    return o ? [mark(o)] : [];
  }
  const a = gg.agents.find((x) => x.channel === id);
  return a ? [face(a)] : [];
}
// The groups whose apps a tab's map asked for (appsFor): each once this page.
const appsAsked = new Set<string>();
/** Group `g`'s apps taken from the page's home, or asked for once of a home without them, if the page has none of them
 * (group-apps.ts reads a group's when a task of it is shown): a tab's box of an app, or of a task, shows its mark from
 * them -- after a reload, before any of that group is shown. Once a page, never again as the home changes; drawn again
 * once taken, or read (renderAgents). */
function appsFor(g: string): void {
  if (H.appsKnown.has(g) || appsAsked.has(g)) return;
  appsAsked.add(g);
  if (!H.appsFromHome(g)) void H.readApps(g, true);
}
/** What a panel's box shows in its screen tab's map (tab-map.ts): an actor's, its avatar's hue and face; an app's, its
 * mark on grey. A task's key for its item (a tab with no map kept of it): its lead's, else its first app's. */
function cellLook(k: string, item: string) {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g);
  if (!gg || id === undefined) return null;
  const n = taskNumber(id);
  if (H.isAppItem(item) || (item === k && n !== null)) appsFor(g); // (its mark, its task's first app, from them)
  if (item === k && n !== null) {
    const o = H.taskApps(gg, n)[0];
    item = o ? H.APP_ITEM + o.id : "";
  } else if (item === k) item = id;
  if (H.isAppItem(item)) {
    const o = H.appInfo(g, item.slice(H.APP_ITEM.length));
    return { app: true, src: o && o.app.mark && !snap() ? `/apps/mark/${encodeURIComponent(o.app.name)}.svg` : null };
  }
  const a = gg.agents.find((x) => x.channel === item);
  return a
    ? {
        hue: (a.avatar_hue && avatar.HUE_MAIN[a.avatar_hue]) || null,
        src: snap() ? null : avatar.avatarSrc(a),
      }
    : null;
}
/** What is in a block, in words, on its card's head: its actors, how many; its apps, by name. */
function blockAbout(k: string): string {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g),
    t = taskNumber(id);
  if (!gg || t === null) return "";
  const n = H.taskActors(gg, t).length,
    apps = H.taskApps(gg, t).map((o) => o.app.label);
  return [n ? plural(n, "agent") : null, apps.length ? [...new Set(apps)].join(", ") : null]
    .filter(Boolean)
    .join(" · ");
}
/** A TASK'S STATES, for its face in its screen tab (tabs.ts marks the most pressing): each of its actors' (statusOf), its
 * lead's first, and its apps' notifications not seen -- each as a mark (a turn and a session starting are both
 * "working"; idle, closed none) and its word as the list says it. */
const TAB_MARK: Readonly<Record<string, string>> = {
  asking: "asking",
  error: "error",
  failed: "error",
  notified: "notified",
  finished: "finished",
  running: "working",
  building: "working",
  background: "background",
};
function taskStates(k: string): { mark: string; said: string }[] {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g);
  if (!gg || id === undefined) return [];
  const t = taskNumber(id);
  const one = H.isAppItem(id) ? H.appInfo(g, id.slice(H.APP_ITEM.length)) : null;
  const lead = t !== null ? H.taskLead(gg, t) : null;
  const actors =
    t !== null
      ? [lead, ...H.taskMembers(gg, t).filter((a) => a !== lead)].filter((a): a is Actor => !!a)
      : one
        ? []
        : gg.agents.filter((a) => a.channel === id);
  const apps = t !== null ? H.taskApps(gg, t) : one ? [one] : [];
  return [...actors.map(statusOf), ...apps.map((o) => H.appStatusOf(g, o.id)).filter((s) => !!s)].map(
    ([cls, said]) => ({ mark: TAB_MARK[cls] || "", said }),
  );
}
/** A task's lead actor (a new tab of the task holds it). */
function taskLeadOf(k: string): string | null {
  const { group: g, id } = parseKey(k),
    gg = gathererNamed(g);
  if (!gg || id === undefined || H.isAppItem(id)) return null;
  const n = taskNumber(id);
  if (n === null) return id;
  return H.taskLead(gg, n)?.channel || null;
}
// the task whose row (or a row of it) is dragged from the list: one task's items only; one not shown with an actor to
// open beside (a task of apps alone opens alone)
function draggedTask(): string | null {
  const drag = carriedRow(); // (a row of the Sidebar's, carried over the page: moves.ts)
  if (!drag) return null;
  const cs = drag.cs || [],
    keys = [...new Set(cs.map((c) => taskKey(drag.g, c)))];
  if (keys.length !== 1 || !keys[0]) return null;
  const k = keys[0];
  return !workPlacer!.tabs.where(k) && cs.some((c) => !H.isAppItem(c)) ? k : null; // open in a tab: not dropped
}
/** A task dropped on the work area from the list, not shown: opened beside the tasks shown (as ⌘+click on its row). */
function openDropped(k: string): void {
  const { group: g, id } = parseKey(k),
    n = taskNumber(id);
  if (n !== null) void I.openTask(g, n, null, { metaKey: true });
  else if (!H.isAppItem(id)) void openTaskBeside(g, k, id);
}

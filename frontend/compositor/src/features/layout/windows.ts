// A WINDOW OF ITS OWN (DESIGN.md, step 29): in the desktop app, something of the page's -- an actor's pane, an app's
// panel, a screen tab -- taken out of the window that shows it into a window of the app's own. Since 29.3 that window is
// a whole Lighthouse, as the app's main window is -- its list, its top bar, its own tabs -- starting with one tab holding
// what was taken out. The desktop app opens it (its preload's `agApp.openWindow`, frontend/desktop/src/main.ts's
// openWindow: the one place every kind of window of the app is opened); in a browser there is none, and nothing here
// offers it.
//
// - OPENED (`openInWindow`, `openItemInWindow`, `openTabInWindow`): from a menu ("Open in new window": a panel's, an app's
//   row's, a tab's), or dragged out of the window and let go there (moves.ts's carried drops: a pane by its head; an
//   item's row of the Sidebar's, an app's panel having no head; a tab off the tabs' bar: `tabWindows`) -- what it starts
//   with told the desktop app as a spec (core/model/layout-window.ts), with where its window goes on the screen if it
//   was let go out of the window: what was taken out there, as big as it was, with this window's list and bars around
//   it (`around`). From a menu, nowhere is said: the desktop app opens it as a browser's new window, as big as this
//   window, a little down and right of it (29.7). Once the desktop app has made the window, it is closed here, as its ×
//   closes it (its actor, its app, go on).
// - DRAGGED OUT AS CHROME'S TABS ARE (29.2: `dragOutStart`, `dragOutEnd`): as a pane, an item's row or a tab starts
//   being dragged, the desktop app is told what it would open, the part of the page to picture and where the pointer
//   holds it -- it has a snapshot of it follow the pointer once it is out of the window, and the window load out of
//   sight meanwhile; let go out there, the window is shown with what was dragged where the snapshot is. However the
//   drag ends, it is told. The page is pictured with the move's mark of the panel out of it (place.css's
//   :root[data-shooting]).
// - ONE WINDOW FOR EACH THING (29.3: `viaWindows`): every window tells the desktop app what it holds -- the tasks in its
//   tabs, the items whose panels it shows -- and is told what the others of its platform hold. A click on something
//   (a row of the list, a notification, a link) another window holds and this one doesn't brings that window in front,
//   showing it as the click would there (`startWindows`' `go`), as Chrome switches to a tab open in another window.
// - IN FRONT (29.3): the desktop app tells each window which of them is in front; what wants the reader pops up only in
//   that one (core/page/window.ts's quietHere: layout.watch's `quiet`), and on the computer only from the main window.
// - A TAB DRAGGED INTO ANOTHER WINDOW (29.3): a tab's drag carries its spec (TAB_TYPE) -- dropped on another window's
//   tabs' bar, it is put there (tabs.ts's takeIn) and closed in the window it came from (the desktop app's word,
//   `onTabTaken`); while it is over that bar, the snapshot is out of sight.
// - A WINDOW OF ITS OWN'S PAGE: the platform's own page, its address saying what it started with (`?window=<spec>`),
//   its layout kept in the window's own storage (core/store/layout.ts), never the main window's. Its last tab closed
//   (tabs.ts's closeShown), the window closes; closed, its tabs close with it (its actors, its apps go on).
// - A LINK OPENED IN A WINDOW OF ITS OWN (29.4: `openAppInWindow`): a link clicked to something in an app whose links
//   open in a new window (the reader's choice: pane-links.ts) and whose panel no window shows -- the app's panel in a
//   window of its own, as one opened from a menu is (where the desktop app puts it: 29.7), its spec carrying
//   what the panel is to be handed (the link); that window's page hands it once its panel is made (`handOnStart`:
//   once, not again as the page loads again). A link to something another window shows or holds: that window in
//   front (`viaWindows`), handed it there.
// - SHOWN ONCE DRAWN (29.5: `drawnOnStart`): the desktop app makes a window of its own out of sight, and shows it once
//   its page says it is drawn -- what it starts with laid out, every panel in sight drawn (each panel's frame seen only
//   once its panel is: apps/host.ts) -- so none of its start is seen, each stage drawn over the last. Every page says
//   so, the main window's too (no window waits on it).
// Another kind is a kind of spec more, opened here the same way.
import { appItem, isApp, parse as parseKey, taskNumber } from "@lighthouse/ui/home/keys";
import {
  handOf,
  handSaid,
  specOf,
  tabSpec,
  tabTaken as tabRead,
  type Hand,
  type TabTaken,
  type WindowSpec,
} from "../../core/model/layout-window";
import { key as itemKey } from "../../core/model/keys";
import { setFront, TAB_TYPE, windowSpecHere } from "../../core/page/window";
import * as store from "../../core/store/layout";
import { closeAppPane, instCache } from "./app-panels";
import { appActor } from "./app-hooks";
import { frames, gathererNamed, snap, state } from "./common";
import * as H from "./home";
import { allPanes, appPaneTask, isAway, openActors, taskKey } from "./open";
import { closeHerePane, closePane } from "./render";
import { workClosed, workPlacer } from "./work-area";
import type { AppPanel, Instance, Pane } from "./types";
import { onShown, shownChanged } from "./shown";
import * as appHost from "../apps/host";
import { drawnInSight } from "../apps/drawn";

/** Where a window's content goes, in this page's own pixels (its viewport's): the desktop app puts it on the screen. */
export interface WindowPlace {
  x: number;
  y: number;
  w: number;
  h: number;
}
/** A point of the page's own pixels; a size. */
type Point = { x: number; y: number };
type Size = { w: number; h: number };
/** How much of a window is around its work area, on each side: its list, its top bar and tabs' bar. */
type Around = { l: number; t: number; r: number; b: number };
/** What another window holds, or this one (29.3): the tasks in its tabs, the items whose panels it shows -- each as the
 * page keys it (`group\0task`, `group\0item`). */
type Holds = { tasks: string[]; items: string[] };
/** What the desktop app's preload gives the page for windows of its own (frontend/desktop/src/preload.cts). */
interface Desktop {
  openWindow?: (spec: WindowSpec, at: WindowPlace | null) => Promise<boolean> | boolean;
  closeWindow?: () => void;
  dragOut?: (
    spec: WindowSpec,
    shot: WindowPlace | null,
    hold: Point,
    size: Size,
    around: Around,
  ) => Promise<boolean> | boolean;
  dragOutEnd?: () => void;
  // (29.3)
  tellHolds?: (holds: Holds) => void;
  onElsewhere?: (cb: (holds: Holds) => void) => void;
  goTo?: (task: string, group: string, item: string, hand?: string) => Promise<boolean> | boolean;
  onGo?: (cb: (group: string, item: string, hand?: string) => void) => void;
  onFront?: (cb: (front: { here: boolean; other: boolean }) => void) => void;
  tabOver?: (on: boolean) => void;
  tabIn?: (tab: string) => void;
  onTabTaken?: (cb: (tab: string) => void) => void;
  // (29.5)
  windowDrawn?: () => void;
}
const desktop = (): Desktop | null => {
  try {
    return (window as unknown as { agApp?: Desktop }).agApp ?? null;
  } catch {
    return null;
  }
};

/** What this page started with, if it is the page of a window of its own (its address says). */
export const windowHere: WindowSpec | null = windowSpecHere;

/** Whether something can be taken into a window of its own here: the desktop app's, any window of it. */
export const canOpenWindows = (): boolean => !snap() && typeof desktop()?.openWindow === "function";

/** A panel's spec, and how it is closed here (as its × closes it) -- and the panel showing it here, if one does. */
interface Taken {
  spec: WindowSpec;
  close: () => void;
  node?: HTMLElement;
}
const actorName = (g: string, c: string): string => appActor(g, c)?.name?.text || "";
/** Actor `c`'s pane `p` of group `g`, as a window's spec. */
function paneTaken(p: Pane, g: string, c: string): Taken | null {
  const task = taskKey(g, c);
  if (!task) return null;
  const spec: WindowSpec = { kind: "item", group: g, item: c, task };
  if (p.view) spec.view = p.view;
  const name = actorName(g, c);
  if (name) spec.name = name;
  return { spec, node: p.node, close: () => void (p === frames.here ? closeHerePane() : closePane(p)) };
}
/** The lead actor of task `task` (its key), if it is a task of several items with one: kept out of sight in a window
 * showing an app of it, its panel alone. */
function leadOf(task: string): string | null {
  const { group, id } = parseKey(task),
    n = taskNumber(id),
    gg = gathererNamed(group);
  return n !== null && gg ? (H.taskLead(gg, n)?.channel ?? null) : null;
}
/** App panel `p`, as a window's spec. */
function panelTaken(p: AppPanel): Taken | null {
  const task = appPaneTask(p);
  if (!task) return null;
  const spec: WindowSpec = { kind: "item", group: p.g, item: appItem(p.instance.id), task, app: p.app.name };
  const shut = leadOf(task);
  if (shut) spec.shut = shut;
  const name = appHost.paneName(p.app, p.instance);
  if (name) spec.name = name;
  return {
    spec,
    node: p.node,
    close: () => {
      workClosed(p.node);
      closeAppPane(p);
    },
  };
}

/** What panel `node` -- an actor's pane, an app's panel -- shows, as a window's spec; none for any other. */
export function takenOf(node: HTMLElement): Taken | null {
  const pane = allPanes().find((p) => p.node === node);
  if (pane) return pane.g && pane.c ? paneTaken(pane, pane.g, pane.c) : null;
  const panel = frames.apps.find((p) => p.node === node);
  return panel ? panelTaken(panel) : null;
}

/** Item `c` of group `g` -- an actor's channel, an app's "app:<id>" -- as a window's spec: its panel's, if one shows it
 * here (closed here once it is in its window), else as the list has it (nothing closed here). */
export function itemTaken(g: string, c: string): Taken | null {
  if (isApp(c)) {
    const id = c.slice("app:".length);
    const panel = frames.apps.find((p) => p.g === g && p.instance.id === id && !p.held);
    if (panel) return panelTaken(panel);
    const inst = instCache.get(id);
    const task = taskKey(g, c);
    if (!inst || !task) return null;
    const spec: WindowSpec = { kind: "item", group: g, item: c, task, app: inst.app };
    const shut = leadOf(task);
    if (shut) spec.shut = shut;
    return { spec, close: () => {} };
  }
  const pane = allPanes().find((p) => p.g === g && p.c === c && !(p === frames.here && isAway()));
  if (pane) return paneTaken(pane, g, c);
  const task = taskKey(g, c);
  if (!task) return null;
  const spec: WindowSpec = { kind: "item", group: g, item: c, task };
  const name = actorName(g, c);
  if (name) spec.name = name;
  return { spec, close: () => {} };
}

/** How much of this window is around its work area (29.3): a window of its own has as much around what it shows. */
export function around(): Around {
  const r = document.querySelector(".work")?.getBoundingClientRect();
  if (!r || r.width <= 0 || r.height <= 0) return { l: 0, t: 0, r: 0, b: 0 };
  const px = (n: number) => Math.max(0, Math.round(n));
  return { l: px(r.left), t: px(r.top), r: px(window.innerWidth - r.right), b: px(window.innerHeight - r.bottom) };
}
/** Where a window goes with what it shows at `at`: as much around it as this window has. */
const grown = (at: WindowPlace, a: Around): WindowPlace => ({
  x: at.x - a.l,
  y: at.y - a.t,
  w: at.w + a.l + a.r,
  h: at.h + a.t + a.b,
});

/** `taken` opened in a window of its own, what it shows at `at` (this page's pixels), the window around it -- none:
 * where the desktop app opens a new window (29.7) -> whether the desktop app made it: closed here then. */
async function opened(taken: { spec: WindowSpec; close: () => unknown } | null, at?: WindowPlace): Promise<boolean> {
  const d = desktop();
  if (!taken || !canOpenWindows() || !d?.openWindow) return false;
  let ok = false;
  try {
    ok = (await d.openWindow(taken.spec, at ? grown(at, around()) : null)) === true;
  } catch (err) {
    console.error(`a window of its own not opened: ${(err as Error).message}`);
  }
  if (ok) taken.close();
  return ok;
}

/** Panel `node` (an actor's pane, an app's panel) in a window of its own -- shown at `at` (let go there), else where
 * the desktop app opens a new window (29.7) -> whether it was. */
export function openInWindow(node: HTMLElement, at?: WindowPlace): Promise<boolean> {
  return opened(takenOf(node), at);
}
/** Item `c` of group `g` in a window of its own, shown at `at` -> whether it was. */
export function openItemInWindow(g: string, c: string, at: WindowPlace): Promise<boolean> {
  return opened(itemTaken(g, c), at);
}

/** (29.4) Instance `inst` of group `g` -- one no panel here shows -- in a window of its own, its panel handed `hand`
 * there once it is made (none: nothing), where the desktop app opens a new window (29.7) -> whether it was. */
export function openAppInWindow(g: string, inst: Instance, hand: Hand | null): Promise<boolean> {
  instCache.set(inst.id, inst);
  const taken = itemTaken(g, appItem(inst.id));
  if (!taken || taken.node || taken.spec.kind !== "item") return Promise.resolve(false); // (shown here: shown here)
  const said = hand ? handSaid(hand) : null;
  if (hand && !said) return Promise.resolve(false); // (too much to carry: opened here)
  const spec: WindowSpec = said ? { ...taken.spec, hand: said } : taken.spec;
  return opened({ spec, close: taken.close });
}

/** (29.4) Whether this window has app item `item` of group `g` already -- a panel of it, shown or kept for another
 * tab; or, an app in no task, a tab here holding it: a link to it is opened here, never in a window of its own. (An app
 * of a task here whose panel is closed is not: its actor stays, the panel opens in a window of its own.) */
export function hasHere(g: string, item: string): boolean {
  if (!isApp(item)) return false;
  const id = item.slice("app:".length);
  if (frames.apps.some((p) => p.g === g && p.instance.id === id)) return true;
  const k = taskKey(g, item);
  return !!k && parseKey(k).id === item && holdsHere().tasks.includes(k);
}

/** Screen tab `id` (its id: tabs.ts's) as a window's spec, and its closing here; none for a tab of no task. */
function tabTaken(id: string): { spec: WindowSpec; close: () => Promise<void> } | null {
  const t = workPlacer?.tabs.takenOut(id);
  return t ? { spec: tabSpec(t.layout, t.tab, t.name), close: t.close } : null;
}
/** Where a tab's screen goes in its window -- the work area's size -- its top left at `at` of the page's. */
function tabPlace(at: Point): WindowPlace {
  const r = document.querySelector(".work")?.getBoundingClientRect();
  return { x: at.x, y: at.y, w: r?.width || window.innerWidth, h: r?.height || window.innerHeight };
}
/** Screen tab `id` in a window of its own, its screen's top left at `at` (let go there; none: where the desktop app
 * opens a new window, 29.7) -> whether it was: the tab closed here then (the only one of a window of its own: that
 * window closed). */
export function openTabInWindow(id: string, at?: Point): Promise<boolean> {
  return opened(tabTaken(id), at && tabPlace(at));
}
/** Where the pointer holds what is dragged out with nothing of it under the pointer (an item's row, a tab): a little in
 * from its top left, as a window is held by its title. */
export const HELD: Point = { x: 40, y: 12 };

// ---- dragged out (29.2: module doc) --------------------------------------------------------------------------------

let draggingOut = false;
/** A drag begun that may end in a window of its own showing `spec`: the desktop app told -- `shot` the part of the page
 * to picture (none: a plain box), `hold` where the pointer holds what is dragged from its top left, `size` its size --
 * and how much of the window would be around it (this one's). Nothing outside it. */
export function dragOutStart(spec: WindowSpec, shot: WindowPlace | null, hold: Point, size: Size): void {
  const d = desktop();
  if (!canOpenWindows() || !d?.dragOut) return;
  if (draggingOut) dragOutEnd();
  draggingOut = true;
  const root = document.documentElement;
  root.dataset.shooting = "";
  const shot_ = shot && shot.w > 0 && shot.h > 0 ? shot : null;
  void Promise.resolve(d.dragOut(spec, shot_, hold, size, around()))
    .catch(() => false)
    .finally(() => delete root.dataset.shooting);
}
/** That drag over -- let go (after any window it opened), or given up: the desktop app told. */
export function dragOutEnd(): void {
  if (!draggingOut) return;
  draggingOut = false;
  try {
    desktop()?.dragOutEnd?.();
  } catch {
    /* (the desktop app's own trouble) */
  }
}
/** Panel `node`'s drag begun, the pointer at (x, y) of the page's: the panel pictured, held where it is pressed. */
export function panelDragOut(node: HTMLElement, x: number, y: number): void {
  const taken = takenOf(node);
  if (!taken) return;
  const r = node.getBoundingClientRect();
  const shot = { x: r.left, y: r.top, w: r.width, h: r.height };
  dragOutStart(taken.spec, shot, { x: x - r.left, y: y - r.top }, { w: r.width, h: r.height });
}
/** Item `c` of group `g`'s row dragged: its panel pictured if one shows it here, at its size (none: `size`). */
export function rowDragOut(g: string, c: string, size: Size): void {
  const taken = itemTaken(g, c);
  if (!taken) return;
  const r = taken.node && !taken.node.hidden ? taken.node.getBoundingClientRect() : null;
  const shot = r && r.width > 0 && r.height > 0 ? { x: r.left, y: r.top, w: r.width, h: r.height } : null;
  dragOutStart(taken.spec, shot, HELD, shot ? { w: shot.w, h: shot.h } : size);
}
/** Where an item's row's window goes, let go at (x, y): its panel's size if one shows it here (none: `size`). */
export function rowPlace(g: string, c: string, x: number, y: number, size: Size): WindowPlace {
  const node = itemTaken(g, c)?.node;
  const r = node && !node.hidden ? node.getBoundingClientRect() : null;
  const s = r && r.width > 0 && r.height > 0 ? { w: r.width, h: r.height } : size;
  return { x: x - HELD.x, y: y - HELD.y, ...s };
}
export { TAB_TYPE };
/** A tab dragged from another window of the app, as its drag carries it -- and its id there. */
export type TabFrom = TabTaken & { from: string };

/** The tabs' bar's drags (tabs.ts's `windows`): a tab dragged -- pictured if it is the tab shown -- and let go out of
 * the window with nothing taking it, in a window of its own there; let go on another window's bar, put there (that
 * window says so: `onTabTaken`). And a tab of another window's dragged over this one's bar: put here, let go there. */
export const tabWindows = {
  /** Tab `id`'s drag begun -> what it carries for another window (TAB_TYPE's; none: nothing). */
  start(id: string): string | null {
    if (!canOpenWindows()) return null;
    const t = tabTaken(id);
    if (!t) return null;
    const r = document.querySelector(".work")?.getBoundingClientRect(),
      shown = workPlacer?.tabs.shownTab().id === id;
    const size = { w: r?.width || window.innerWidth, h: r?.height || window.innerHeight };
    dragOutStart(t.spec, shown && r ? { x: r.left, y: r.top, ...size } : null, HELD, size);
    return JSON.stringify({ origin: location.origin, spec: t.spec });
  },
  end(id: string, x: number, y: number, none: boolean): void {
    if (none && outsideWindow(x, y) && canOpenWindows())
      void openTabInWindow(id, { x: x - HELD.x, y: y - HELD.y }).finally(dragOutEnd);
    else dragOutEnd();
  },
  /** Whether a drag carrying `types` is a tab another window of the app's can put here. */
  accepts(types: readonly string[]): boolean {
    return canOpenWindows() && types.includes(TAB_TYPE);
  },
  /** That tab over this window's bar, or off it: its snapshot out of sight meanwhile. */
  over(on: boolean): void {
    try {
      desktop()?.tabOver?.(on);
    } catch {
      /* (the desktop app's own trouble) */
    }
  },
  /** What that tab's drag carries (TAB_TYPE's), let go here -> the tab and its tasks' records, if it is one of this
   * platform's: the window it came from told it was taken (the desktop app's word, closed there). */
  taken(carried: string): TabFrom | null {
    let raw: { origin?: unknown; spec?: unknown };
    try {
      raw = JSON.parse(carried) as typeof raw;
    } catch {
      return null;
    }
    const spec = raw && raw.origin === location.origin ? specOf(raw.spec) : null;
    const t = spec?.kind === "tab" ? tabRead(spec.layout) : null;
    if (!spec || spec.kind !== "tab" || !t) return null;
    try {
      desktop()?.tabIn?.(spec.tab);
    } catch {
      /* (the desktop app's own trouble) */
    }
    return { ...t, from: spec.tab };
  },
};

/** Whether (x, y), of this page's, is outside its window: a drag let go there. */
export const outsideWindow = (x: number, y: number): boolean =>
  x < 0 || y < 0 || x >= window.innerWidth || y >= window.innerHeight;

// ---- one window for each thing (29.3: module doc) -------------------------------------------------------------------

/** What the app's other windows of this platform hold, as the desktop app last said (none: no other is told of). */
let others: { tasks: Set<string>; items: Set<string> } | null = null;
let going = false; // another window's click being shown here: shown here, whatever the others hold

/** What this window holds: the tasks in its tabs, the items whose panels it shows. */
export function holdsHere(): Holds {
  const l = store.now();
  const items = new Set<string>();
  for (const [g, c] of openActors()) items.add(itemKey(g, c));
  for (const p of frames.apps) if (!p.held) items.add(itemKey(p.g, appItem(p.instance.id)));
  return { tasks: [...new Set(l.tabs.flatMap((t) => t.tasks))].sort(), items: [...items].sort() };
}

/** Whether another window should take a click on task `k` (on its item `item`, if one): it shows that item and this one
 * doesn't, or holds that task and this one doesn't. */
export function elsewhere(
  k: string,
  item: string | null,
  here: Holds,
  there: { tasks: Set<string>; items: Set<string> },
): boolean {
  const { group, id } = parseKey(k);
  const it = itemKey(group, item ?? id);
  return (there.items.has(it) && !here.items.includes(it)) || (there.tasks.has(k) && !here.tasks.includes(k));
}

/** A click (`ev`) on task `k` -- on its item `item`, if one -- that another window of the app's takes (`elsewhere`):
 * that window in front, showing it as the click would there -- an app's panel there handed `hand`, if one (29.4: a
 * link) -> whether one did (nothing more to do here). ⌥ and Shift keep it here; a tab being shown, too. */
export async function viaWindows(
  k: string | null,
  ev: { inTabs?: boolean; altKey?: boolean; shiftKey?: boolean } | null | undefined,
  item: string | null = null,
  hand: Hand | null = null,
): Promise<boolean> {
  const d = desktop();
  if (!k || !others || going || !d?.goTo || snap() || ev?.inTabs || ev?.altKey || ev?.shiftKey) return false;
  if (!elsewhere(k, item, holdsHere(), others)) return false;
  const { group, id } = parseKey(k);
  const said = hand ? handSaid(hand) : null;
  try {
    return (await (said ? d.goTo(k, group, item ?? id, said) : d.goTo(k, group, item ?? id))) === true;
  } catch {
    return false;
  }
}

let started = false;
let toldHolds = "";
/** (29.4) App item `item`'s panel ("app:<id>") handed `hand`, if one shows here -> whether one did. */
function handTo(item: string, hand: Hand): boolean {
  if (!isApp(item)) return false;
  const id = item.slice("app:".length);
  const p = frames.apps.find((q) => !q.held && q.instance.id === id);
  if (!p) return false;
  p.panel.intent(hand.intent, hand.data); // (held by its host till a panel just made has connected)
  return true;
}
const HANDED = "lighthouse.window.handed"; // (this window's storage: its spec's hand handed already)
/** (29.4) A window of its own opened for a link: its panel handed it once it is made -- once for the window, not again
 * as its page loads again; given up after a while (its panel never made). */
function handOnStart(): void {
  const spec = windowHere;
  const hand = spec?.kind === "item" && spec.hand ? handOf(spec.hand) : null;
  if (!spec || spec.kind !== "item" || !hand) return;
  try {
    if (sessionStorage.getItem(HANDED)) return;
  } catch {
    /* (no storage: handed each time it loads) */
  }
  const item = spec.item;
  let stop: (() => void) | null = null;
  const done = () => {
    stop?.();
    stop = null;
    clearTimeout(late);
  };
  const tryHand = () => {
    if (!handTo(item, hand)) return;
    try {
      sessionStorage.setItem(HANDED, "1");
    } catch {
      /* (as above) */
    }
    done();
  };
  const late = setTimeout(done, 120_000);
  stop = onShown(tryHand);
  tryHand();
}

/** (29.5) ms a page waits at most for what it starts with to be drawn, before it says it is anyway */
const DRAWN_LATE = 2500;
/** (29.5) Whether what this page starts with is laid out: the home read, and -- a window of its own's -- its item shown
 * (an app's panel, an actor's pane); else something shown. */
function laidOut(): boolean {
  if (!state.home) return false;
  const spec = windowHere;
  if (spec?.kind === "item") {
    if (isApp(spec.item)) {
      const id = spec.item.slice("app:".length);
      return frames.apps.some((p) => !p.held && p.g === spec.group && p.instance.id === id);
    }
    return allPanes().some((p) => p.g === spec.group && p.c === spec.item);
  }
  return frames.apps.some((p) => !p.held) || allPanes().some((p) => !!p.c);
}
/** (29.5) The desktop app told, once, that this page is drawn: what it starts with laid out and every panel in sight
 * drawn, two frames on -- DRAWN_LATE at most. A window it made out of sight is shown then (frontend/desktop/src/main.ts's
 * shownDrawn). */
function drawnOnStart(d: Desktop): void {
  if (!d.windowDrawn) return;
  let told = false,
    waiting = false;
  let stop = () => {};
  const tell = () => {
    if (told) return;
    told = true;
    stop();
    clearTimeout(late);
    d.windowDrawn?.();
  };
  const late = setTimeout(tell, DRAWN_LATE);
  const check = () => {
    if (told || waiting || !laidOut()) return;
    waiting = true;
    void Promise.all(drawnInSight()).then(() =>
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          waiting = false;
          if (laidOut()) tell();
        }),
      ),
    );
  };
  stop = onShown(check);
  check();
}

/** The page's part in the app's windows (once, as the page starts: app/start.ts) -- a window of its own's marked so
 * (its root's data-window, its spec's kind); in the desktop app, what it holds told as it changes, what the others hold
 * heard, another window's click shown here (`go`: as a click on its row shows it), which window is in front heard, and a
 * tab of its taken by another window closed. */
export function startWindows(go: (group: string, item: string) => Promise<void>): void {
  if (started) return;
  started = true;
  if (windowHere) document.documentElement.dataset.window = windowHere.kind;
  const d = desktop();
  if (!d || snap()) return;
  handOnStart();
  drawnOnStart(d);
  d.onElsewhere?.((h) => {
    others = { tasks: new Set(h?.tasks || []), items: new Set(h?.items || []) };
  });
  d.onGo?.((group, item, hand) => {
    going = true;
    void go(group, item)
      .then(() => {
        const h = typeof hand === "string" ? handOf(hand) : null;
        if (h) handTo(item, h);
      })
      .catch((err: unknown) => console.error(`not shown here: ${(err as Error).message || err}`))
      .finally(() => (going = false));
  });
  d.onFront?.((f) => {
    setFront(f);
    shownChanged();
  });
  d.onTabTaken?.((id) => {
    const t = tabTaken(id);
    if (t) void t.close();
  });
  if (!d.tellHolds) return;
  let due = false;
  const tell = () => {
    due = false;
    const h = holdsHere(),
      now = JSON.stringify(h);
    if (now === toldHolds) return;
    toldHolds = now;
    d.tellHolds?.(h);
  };
  onShown(() => {
    if (due) return;
    due = true;
    requestAnimationFrame(() => setTimeout(tell, 0));
  });
  tell();
}

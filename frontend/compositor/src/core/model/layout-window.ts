// A WINDOW OF ITS OWN (DESIGN.md, step 29): what a window of the desktop app opened for something of the page's starts
// with -- its `spec`, read from the page's address (`?window=<the spec as JSON>`) -- and the layout the page there starts
// from. Since 29.3 every such window is a whole Lighthouse (its list, top bar and tabs' bar), the spec its first layout:
// an ITEM, an actor's pane or an app's panel, taken out of the window that showed it -- one tab, that item alone in it;
// a screen TAB (29.2), a whole screen of tasks taken off the tabs' bar, as it was laid out; or a window's whole layout
// as it was KEPT (29.3: the app relaunched on new code opens its windows again so). The spec is the one shape every
// opener hands the desktop app (a panel or a tab dragged out of the window, "Open in new window" in its menu) and the
// desktop app hands the window's page back, so another kind is one more case here, its layout one more case of
// `windowLayout`. (29.4) An app's item may carry what its panel is to be HANDED once it is made -- a link clicked in
// another window, opened in a window of its own (`hand`: an intent and its data, as JSON).
// Pure: no DOM, no storage, no clock but `now` given.
import { KEY, load, type Layout, type Left, type Tab, type TaskLayout } from "./layout";

/** An item of a group's, in a window of its own: an actor's pane (`item` its channel; `view`, the view its pane showed)
 * or an app's panel (`item` "app:<its instance's id>", `app` the app's name) -- `task` the key of the task it is in, as
 * the page that opened the window read it (`group\0channel`, `group\0app:<id>`, `group\0t<n>`); `name` what the
 * window is called meanwhile, till its page has the home. */
export interface WindowItem {
  kind: "item";
  group: string;
  item: string;
  task: string;
  view?: string;
  app?: string;
  /** an app's panel's: an actor of its task, kept out of sight with it (as its pane's × leaves it), so the panel is
   * shown alone -- none: a task of apps alone */
  shut?: string;
  name?: string;
  /** (29.4) an app's panel's: what it is handed once it is made, as JSON -- {intent, data} (Hand) */
  hand?: string;
}
/** (29.4) What an app's panel is handed: an intent (a link's "link", a web page's "open-url") and its data. */
export interface Hand {
  intent: string;
  data: Record<string, unknown>;
}
/** A screen tab in a window of its own (29.2): `tab` its id in the window it was taken from, `layout` what the window
 * shows -- that tab and its tasks' records ({tab, tasks}: core/model/layout.ts's), as JSON -- `name`, as for an item. */
export interface WindowTab {
  kind: "tab";
  tab: string;
  layout: string;
  name?: string;
}
/** (29.3) A window's whole layout, as its page kept it (`layout`: as the layout's store keeps it, JSON), to open it again
 * as it was; `name`, as for an item. */
export interface WindowKept {
  kind: "kept";
  layout: string;
  name?: string;
}
/** What a window of its own starts with. */
export type WindowSpec = WindowItem | WindowTab | WindowKept;
/** A tab's window's layout, read: the tab, and its tasks' records. */
export interface TabTaken {
  tab: Tab;
  tasks: Record<string, TaskLayout>;
}

/** The query's name the spec goes under in a window's address. */
export const WINDOW_PARAM = "window";
const APP = "app:";
const MAX = 2000; // characters a spec's string may have, at most: a key, a name
/** characters a tab's layout may have, at most (its tasks' records, as JSON): the desktop app's own limit too */
export const MAX_LAYOUT = 200_000;

const str = (v: unknown): string | null => (typeof v === "string" && v.length <= MAX ? v : null);
const strs = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");
const obj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** A tab's window's `layout` read, if it is one: a tab (an id, its tasks' keys) and a record for each of its tasks
 * there is one of -- nothing else of the layout's. */
export function tabTaken(layout: string): TabTaken | null {
  if (layout.length > MAX_LAYOUT) return null;
  let raw: unknown;
  try {
    raw = JSON.parse(layout);
  } catch {
    return null;
  }
  if (!obj(raw) || !obj(raw.tab) || !obj(raw.tasks)) return null;
  const t = raw.tab;
  if (typeof t.id !== "string" || !t.id || !strs(t.tasks)) return null;
  const tab: Tab = {
    id: t.id,
    name: typeof t.name === "string" ? t.name : "",
    tasks: t.tasks,
    screen: obj(t.screen) ? (t.screen as unknown as Tab["screen"]) : null,
    focus: typeof t.focus === "string" ? t.focus : null,
  };
  if (typeof t.page === "string" && t.page) tab.page = t.page;
  if (Array.isArray(t.map)) tab.map = t.map as Tab["map"];
  const tasks: Record<string, TaskLayout> = {};
  for (const k of tab.tasks) {
    const r = raw.tasks[k];
    if (obj(r) && typeof r.at === "number") tasks[k] = r as unknown as TaskLayout;
  }
  return { tab, tasks };
}
/** A kept window's `layout` read, if it is one: the layout's store's own reading of it (core/model/layout.ts's load),
 * only if it holds tabs of its own. */
export function keptLayout(layout: string): Layout | null {
  if (layout.length > MAX_LAYOUT) return null;
  try {
    const raw = JSON.parse(layout) as { tabs?: unknown };
    if (!obj(raw) || !Array.isArray(raw.tabs) || !raw.tabs.length) return null;
  } catch {
    return null;
  }
  return load((k) => (k === KEY ? layout : null));
}
/** Tab `tab` -- with its tasks' records of `l` -- as a window's spec. */
export function tabSpec(l: Layout, tab: Tab, name = ""): WindowTab {
  const tasks: Record<string, TaskLayout> = {};
  for (const k of tab.tasks) if (l.tasks[k]) tasks[k] = l.tasks[k];
  const kept: Tab = { ...tab };
  delete kept.draft; // (a new-tab page's typing stays with the window it was typed in)
  const spec: WindowTab = { kind: "tab", tab: tab.id, layout: JSON.stringify({ tab: kept, tasks }) };
  if (name) spec.name = name;
  return spec;
}

/** `raw` as a spec, if it is one (each field checked: what came over a window's address, or the desktop app). */
export function specOf(raw: unknown): WindowSpec | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (r.kind === "kept") {
    const layout = typeof r.layout === "string" ? r.layout : null;
    if (!layout || !keptLayout(layout)) return null;
    const spec: WindowKept = { kind: "kept", layout };
    const name = str(r.name);
    if (name) spec.name = name;
    return spec;
  }
  if (r.kind === "tab") {
    const tab = str(r.tab),
      layout = typeof r.layout === "string" ? r.layout : null;
    if (!tab || !layout || !tabTaken(layout)) return null;
    const spec: WindowTab = { kind: "tab", tab, layout };
    const name = str(r.name);
    if (name) spec.name = name;
    return spec;
  }
  if (r.kind !== "item") return null;
  const group = str(r.group),
    item = str(r.item),
    task = str(r.task);
  if (!group || !item || !task) return null;
  const app = str(r.app);
  if (item.startsWith(APP) && (!app || item.length === APP.length)) return null; // (an app's: its app named)
  const spec: WindowItem = { kind: "item", group, item, task };
  const view = str(r.view),
    name = str(r.name);
  if (view && !item.startsWith(APP)) spec.view = view;
  if (app && item.startsWith(APP)) spec.app = app;
  const shut = str(r.shut);
  if (shut && item.startsWith(APP) && !shut.startsWith(APP)) spec.shut = shut;
  if (name) spec.name = name;
  const hand = str(r.hand);
  if (hand && item.startsWith(APP) && handOf(hand)) spec.hand = hand;
  return spec;
}

/** (29.4) A spec's `hand` read, if it is one: an intent named, its data an object. */
export function handOf(raw: string): Hand | null {
  let h: unknown;
  try {
    h = JSON.parse(raw);
  } catch {
    return null;
  }
  return obj(h) && typeof h.intent === "string" && h.intent && obj(h.data) ? { intent: h.intent, data: h.data } : null;
}
/** (29.4) `hand` as a spec carries it, if it fits (a field's most: MAX); none, too long. */
export function handSaid(hand: Hand): string | null {
  const s = JSON.stringify({ intent: hand.intent, data: hand.data });
  return s.length <= MAX ? s : null;
}

/** The spec a page's address carries (its query, `location.search`), if one does: a page of a window of its own. */
export function specIn(search: string): WindowSpec | null {
  const v = new URLSearchParams(search).get(WINDOW_PARAM);
  if (!v) return null;
  try {
    return specOf(JSON.parse(v));
  } catch {
    return null;
  }
}

/** The query of a window's address for `spec` (with no "?"). */
export const queryOf = (spec: WindowSpec): string =>
  new URLSearchParams({ [WINDOW_PARAM]: JSON.stringify(spec) }).toString();

/** Whether `spec` is of an app's panel (else an actor's pane, a tab or a window kept). */
export const isAppItem = (spec: WindowSpec): boolean => spec.kind === "item" && spec.item.startsWith(APP);

/** Whether what a page opens on by itself as it loads (its first actor) stands for the tasks its tab keeps, when it
 * shows the same ones -- the tab not entered again (tabs.ts's start): in the app's main window (`spec` none), and in a
 * window of an actor's own, which opens on that actor. Never in an app's own (29.4): its task is entered as kept, its
 * actor out of sight (`shut`) -- else the actor the page picked by itself, of the same task, stays in sight under the
 * panel. Nor in a tab's window, nor a window kept. */
export const openedOnStands = (spec: WindowSpec | null): boolean => !spec || (spec.kind === "item" && !isAppItem(spec));

/** The layout a window of its own starts from: one screen tab showing the item's task -- with that item alone open
 * in it, as a task left so is opened again (remember.ts, facts.ts): an actor's pane, the page's own (in the view it
 * showed); or an app's panel, its task's actor out of sight (`shut`: its pane closed by the reader, its apps alone).
 * A tab's: that tab, its tasks as they were left -- shown again as a tab shown again is (tabs.ts's start). A window
 * kept: its layout as it was kept. */
export function windowLayout(spec: WindowSpec, now: number, id = "w"): Layout {
  if (spec.kind === "kept")
    return (
      keptLayout(spec.layout) ?? {
        tabs: [{ id, name: "", tasks: [], screen: null, focus: null }],
        current: id,
        tasks: {},
      }
    );
  if (spec.kind === "tab") {
    const taken = tabTaken(spec.layout);
    if (!taken) return { tabs: [{ id, name: "", tasks: [], screen: null, focus: null }], current: id, tasks: {} };
    return { tabs: [taken.tab], current: taken.tab.id, tasks: taken.tasks };
  }
  const app = isAppItem(spec);
  const instance = spec.item.slice(APP.length);
  const left: Left = {
    actors: app ? [] : [spec.item],
    apps: app ? [{ app: spec.app || "", id: instance }] : [],
    focus: app ? null : spec.item,
    focusApp: app ? instance : null,
    views: !app && spec.view ? { [spec.item]: spec.view } : {},
    shut: app ? (spec.shut ?? null) : null,
    at: now,
  };
  return {
    tabs: [{ id, name: "", tasks: [spec.task], screen: null, focus: spec.task }],
    current: id,
    tasks: { [spec.task]: { left, at: now } },
    panes: { here: app ? null : [spec.group, spec.item], others: [] },
    apps: app ? [{ app: spec.app || "", instance, g: spec.group }] : [],
  };
}

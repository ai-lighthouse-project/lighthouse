// A home and the page's facts about it, for the list's tests: what each derivation reads (ListCtx), and the reader's
// choices with nothing shown (ListView).
import { actorOf, appListedOf, gathererOf, homeOf } from "../core/api/testing";
import type { ListView } from "./rows";
import { listFrom, type ListViews } from "@lighthouse/ui/home/list";
import type { Actor, AppItem, Gatherer, ListCtx, ListHome } from "./types";

/** An actor of gatherer `g`, at rest, seen: its key set as the page sets it. */
export const actor = (g: string, channel: string, more: Partial<Actor> = {}): Actor => ({
  ...actorOf(channel, { status: "idle", last: 100, created: 100 }),
  key: `${g}\u0000${channel}`,
  ...more,
});

export const gatherer = (name: string, agents: Actor[], more: Partial<Gatherer> = {}): Gatherer => ({
  ...gathererOf(name, { last: 1000 }),
  agents,
  ...more,
});

/** The list's tree as its views have it (the tree, the tasks, the hidden marks), a test's way to give it: the home's
 * `nodes` and `items` made of them (@lighthouse/ui's listFrom). */
export type ViewsGiven = Partial<ListViews>;

/** The context of `home` -- the list's tree given as `nodes` and `items`, or as the views (ViewsGiven) --: every actor
 * seen as of its last activity unless `seenAt` says otherwise; no turn opened ahead (`opened`), no apps unless given. */
export function ctxOf(
  given: Partial<ListHome> & ViewsGiven & { gatherers: Gatherer[] },
  more: {
    seenAt?: Record<string, number>;
    opened?: string[];
    apps?: Record<string, AppItem[]>;
    snapshot?: boolean;
  } = {},
): ListCtx {
  const { tree, tasks, hiding, ...rest } = given;
  const views = { tree, tasks, hiding };
  const old = Object.values(views).some((v) => v !== undefined);
  const home = { ...rest, ...(old ? listFrom(views) : {}) } as Partial<ListHome> & { gatherers: Gatherer[] };
  const seenAt: Record<string, number> = {};
  for (const g of home.gatherers) for (const a of g.agents) if (a.key && a.last) seenAt[a.key] = a.last;
  return {
    home: { ...homeOf({ home: "/home", now: 2000 }), ...home },
    snapshot: !!more.snapshot,
    now: () => 2000,
    seenAt: { ...seenAt, ...(more.seenAt || {}) },
    opened: (a) => (more.opened || []).includes(a.channel),
    apps: (gname) => (more.apps || {})[gname] || [],
  };
}

/** An app's open instance in group `g`. */
export const app = (g: string, id: string, more: Partial<AppItem> = {}): AppItem => ({
  app: appListedOf("notepad", { label: "Notepad" }),
  id,
  title: "",
  detail: "",
  name: "",
  folder: null,
  group: g,
  inst: {},
  ...more,
});

/** Nothing folded, opened, selected or shown; `more` over it. */
export const viewOf = (more: Partial<ListView> = {}): ListView => ({
  foldOpen: { Closed: new Set(), Saved: new Set() },
  closedPages: new Map(),
  foldersOpen: new Set(),
  picks: { g: null, cs: new Set() },
  renaming: null,
  folderEdit: null,
  folderClosing: null,
  adding: null,
  open: [],
  focused: null,
  selected: null,
  away: false,
  appSelected: null,
  appsOnly: null,
  agentsFolded: false,
  selectedTask: null,
  appPanels: new Set(),
  tab: () => null,
  ...more,
});

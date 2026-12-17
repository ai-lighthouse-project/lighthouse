// (Step 35) MANAGE GROUPS' FOLDERS: each folder of the list, in the list's order (its tree from the top, each level by
// place: @lighthouse/ui's kidFolders), with the group its "+" starts new actors and apps in -- its own setting, or its
// parent's (none set) -- and the list's top's, the home's start group, read only. A folder's setting changes what starts
// in it from then on, and moves no one; "Put everything in it in…" puts each actor and app window filed in it, or in a
// folder in it, in one group (tree.set_group's `move`), each staying where it is filed -- asked first (ask.ts), these
// words saying who changes group, from which, and that nothing moves in the list.
import { ALONE, startGroupOf, topGroup } from "@lighthouse/ui/home/folder-groups";
import * as H from "./home";
import { mvCount, type PlanApp, type Words } from "./words";
import type { Ctx, Gatherer } from "./types";

export interface MgFolderRow {
  kind: "folder";
  key: string;
  id: number;
  /** its node ("folder:<n>") */
  node: string;
  name: string;
  /** its path from the list's top ("making_ag / Lighthouse default grouping") */
  path: string;
  /** how deep it is (0: at the top) */
  depth: number;
  hidden: boolean;
  /** its own setting (a group's name, ALONE); null: its parent's */
  own: string | null;
  /** the group what starts in it gets now (its own, else the nearest above it, else the top's) */
  starts: string;
  /** the group its parent gives (what "Its parent's" means) */
  parent: string;
}
export interface MgTopRow {
  kind: "top";
  key: "top";
  starts: string;
}

/** A group's title by its name; "On its own" for ALONE. */
export function groupSaid(ctx: Ctx, name: string): string {
  if (name === ALONE || name.startsWith(ALONE)) return "On its own";
  const g = H.gathererNamed(ctx, name);
  return g ? H.titleOf(g) : name;
}

/** The list's top, then every folder, in the list's order. */
export function buildFolders(ctx: Ctx): [MgTopRow, ...MgFolderRow[]] {
  const home = ctx.home as Parameters<typeof startGroupOf>[0];
  const out: MgFolderRow[] = [];
  const walk = (parent: number | null, depth: number) => {
    for (const f of H.kidFolders(ctx, parent)) {
      const node = `folder:${f.id}`;
      out.push({
        kind: "folder",
        key: `f:${f.id}`,
        id: f.id,
        node,
        name: f.name,
        path: H.folderPath(ctx, f.id),
        depth,
        hidden: H.hiddenAt(ctx, f.id),
        own: f.group || null,
        starts: startGroupOf(home, node),
        parent: startGroupOf(home, parent === null ? null : `folder:${parent}`),
      });
      walk(f.id, depth + 1);
    }
  };
  walk(null, 0);
  return [{ kind: "top", key: "top", starts: topGroup(home) }, ...out];
}

/** The groups a folder's setting may name: every group (not one on its own), by title, then on its own. */
export function settingChoices(ctx: Ctx): { name: string; title: string }[] {
  return [
    ...ctx.home.gatherers
      .filter((g) => !g.alone)
      .map((g) => ({ name: g.name, title: H.titleOf(g) }))
      .sort((x, y) => x.title.localeCompare(y.title, undefined, { sensitivity: "base" })),
    { name: ALONE, title: "On its own" },
  ];
}

/** What is filed in folder `id` (or a folder in it) and not of group `to`: its actors (not a coordinator agent), its app
 * windows (not a first party app's), and the groups they are in now -- what "Put everything in it in `to`" moves. */
export function notIn(ctx: Ctx, id: number, to: string): { actors: string[]; apps: string[]; from: Gatherer[] } {
  const actors = H.actorsWithin(ctx, id).filter(({ g }) => g.name !== to);
  const apps = ctx.home.gatherers.flatMap((g) =>
    g.name === to
      ? []
      : ctx
          .apps(g.name)
          .filter((o) => !o.app.first_party)
          .filter((o) => {
            const at = H.appFolder(ctx, o.id);
            return at !== null && H.within(ctx, at, id);
          })
          .map((o) => ({ g, id: o.id })),
  );
  const from = [...new Set([...actors.map(({ g }) => g as Gatherer), ...apps.map((x) => x.g)])];
  return { actors: actors.map(({ a }) => a.channel), apps: apps.map((x) => x.id), from };
}

/** The groups "Put everything in it in…" offers for folder `id`: those something in it would move into. */
export function putChoices(ctx: Ctx, id: number): Gatherer[] {
  return ctx.home.gatherers
    .filter((g) => !g.alone)
    .filter((g) => {
      const w = notIn(ctx, id, g.name);
      return w.actors.length + w.apps.length > 0;
    })
    .sort((x, y) => H.titleOf(x).localeCompare(H.titleOf(y), undefined, { sensitivity: "base" }));
}

/** The server's plan of a folder's move (tree.set_group's `move` with `plan`): for each group it takes from, the actors
 * and the apps that go. */
export interface PutPlan {
  plans: { from: string; actors?: string[]; apps?: PlanApp[] }[];
}

/** What "Put everything in `f` in `to`" says first: who joins `to` from which groups, sharing context with its actors from
 * their next call; the apps; that nothing moves in the list; what starts in it from then on. */
export function putAllLines(w: Words, f: { name: string }, to: Gatherer, plan: PutPlan): string[] {
  const actors = plan.plans.flatMap((p) => p.actors || []).filter((c) => !c.startsWith("app:"));
  const apps = plan.plans.flatMap((p) => p.apps || []);
  const appWindows = plan.plans.flatMap((p) => (p.actors || []).filter((c) => c.startsWith("app:")));
  const nApps = Math.max(apps.length, appWindows.length);
  const from = [...new Set(plan.plans.map((p) => groupSaid(w.ctx, p.from)))];
  const others = to.agents.filter((a) => !H.isCoordinator(a)).length;
  const joining = [
    ...(actors.length ? [mvCount(actors.length, "agent")] : []),
    ...(nApps ? [mvCount(nApps, "app")] : []),
  ].join(" and ");
  const one = actors.length + nApps === 1;
  const lines = [
    `Its ${joining} (from ${from.join(", ")}) ${one ? "joins" : "join"} ${H.titleOf(to)} and ${one ? "shares" : "share"} ` +
      `context with its ${mvCount(others, "agent")} from ${one ? "its" : "their"} next call; ` +
      `${one ? "its context is" : "each one's context is"} rebuilt then.`,
  ];
  const named = (x: PlanApp) => w.label(x.app) + (x.title && x.title !== w.label(x.app) ? ` (${x.title})` : "");
  const closing = apps.filter((x) => x.joins);
  for (const x of closing)
    lines.push(`${named(x)} closes because ${H.titleOf(to)} has its own. Its agents will use that one.`);
  lines.push("Nothing moves in the list: each agent and app stays where it is filed.");
  lines.push(`What starts in ${f.name} goes into ${H.titleOf(to)} from now on.`);
  return lines;
}

/** The actors that move, by name, when more than one (the question's list). */
export function putNames(ctx: Ctx, plan: PutPlan): { shown: string[]; more: number } | null {
  const channels = new Set(plan.plans.flatMap((p) => p.actors || []));
  const moving = ctx.home.gatherers.flatMap((g) => g.agents.filter((a) => channels.has(a.channel)));
  if (moving.length < 2) return null;
  const shown = moving.slice(0, 6);
  return { shown: shown.map(H.actorTitle), more: moving.length - shown.length };
}

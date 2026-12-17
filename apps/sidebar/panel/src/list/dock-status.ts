// WHAT AN APP'S DOCK ICON SAYS: what its agents are doing -- waiting on the reader, stopped on an error, at work, at
// work in the background (apps-part.ts's `pressing`) -- else an unread notification of it. A notification never takes
// the place of that work: the Dock marks one apart (PinnedApps.tsx's second dot), so an app whose agent works while a
// notice of it is unread says both. Its agents: each open instance's own (its task's, tasks.ts) and every other agent
// the app started, in any group -- its role names the app (asked.ts's `roleOf`): one of an instance since closed, a
// job's (Mail's sorting, Paper news' picks) -- so an agent of the app at work shows on its icon, its window open or not.
import { roleOf } from "@lighthouse/ui/asked";
import { pressing } from "./apps-part";
import { NOTIFIED, statusOf } from "./status";
import { appTaskOf, taskActors } from "./tasks";
import type { Actor, AppItem, Gatherer, ListCtx, Status } from "./types";

/** An app's own agent, with the instance its role names (`key`) and the group it is in. */
export interface OwnAgent {
  g: Gatherer;
  a: Actor;
  key: string;
}

/** Every app's own agents not closed, by the app's name: one pass over the home's agents for a draw. */
export function ownAgents(ctx: ListCtx): Map<string, OwnAgent[]> {
  const by = new Map<string, OwnAgent[]>();
  for (const g of ctx.home.gatherers)
    for (const a of g.agents) {
      const role = roleOf(a.role ?? a.session?.role);
      if (!role || a.status === "closed") continue;
      const list = by.get(role.app) ?? [];
      list.push({ g, a, key: role.key });
      by.set(role.app, list);
    }
  return by;
}

/** What the agents of an app's instance are doing: those of its task and the app's own agents its role names it for;
 * none at work, null. */
export function instanceWork(ctx: ListCtx, g: Gatherer, item: AppItem, own: Map<string, OwnAgent[]>): Status | null {
  const task = appTaskOf(ctx, item.id);
  const states = task === null ? [] : taskActors(ctx, g, task).map((a) => statusOf(ctx, a, g.name));
  for (const o of own.get(item.app.name) ?? []) if (o.key === item.id) states.push(statusOf(ctx, o.a, o.g.name));
  return pressing(states);
}

/** What the app's other own agents are doing: those of no instance open (`open`, the ids of its instances that are). */
export function strayWork(
  ctx: ListCtx,
  own: Map<string, OwnAgent[]>,
  app: string,
  open: ReadonlySet<string>,
): Status | null {
  return pressing((own.get(app) ?? []).filter((o) => !open.has(o.key)).map((o) => statusOf(ctx, o.a, o.g.name)));
}

/** The icon's status: its agents' work, else its notification unread; neither, null. */
export const iconStatus = (work: Status | null, notified: boolean): Status | null =>
  work ?? (notified ? NOTIFIED : null);

/** The icon's status over all of an app's instances (each's as `iconStatus` said it) and its stray agents' work: the
 * most pressing work of any, else a notification of any unread -- one instance's notice never hides another's work. */
export function dockStatus(
  instances: readonly { status: Status | null; notified: boolean }[],
  stray: Status | null,
): Status | null {
  const work = pressing([...instances.map(({ status }) => (status?.[0] === NOTIFIED[0] ? null : status)), stray]);
  return iconStatus(
    work,
    instances.some(({ notified }) => notified),
  );
}

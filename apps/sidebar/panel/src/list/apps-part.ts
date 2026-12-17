// Agent tasks remain reachable together in the sidebar, including tasks whose app has no panel -- each where its agents
// are filed (an app's own: the App agents folder, DESIGN.md 44.8), not above the tree.
import {
  actorTitle,
  appTaskOf,
  hasPanel,
  taskActors,
  taskApps,
  taskById,
  taskLead,
  taskMembers,
  tasksOf,
} from "./tasks";
import { roleOf } from "@lighthouse/ui/asked";
import { boxGroups, closedKids, folderById } from "./tree";
import type { Actor, Gatherer, ListCtx, Status } from "./types";

/** Tasks with agents that need a group row in the Agents list. */
export function agentTaskEntries(ctx: ListCtx): { g: Gatherer; task: number }[] {
  const out: { g: Gatherer; task: number }[] = [],
    tasks = new Set<string>();
  for (const g of ctx.home.gatherers)
    for (const o of ctx.apps(g.name)) {
      if (o.app.first_party || !hasPanel(o.app)) continue;
      const t = appTaskOf(ctx, o.id);
      if (t !== null && taskMembers(ctx, g, t).length) {
        const k = `${g.name}\u0000${t}`;
        if (tasks.has(k)) continue; // Older tasks can have several apps, listed together in the task card.
        tasks.add(k);
        out.push({ g, task: t });
      }
    }
  for (const g of ctx.home.gatherers)
    for (const t of tasksOf(ctx).tasks) {
      const k = `${g.name}\u0000${t.id}`;
      if (tasks.has(k) || taskApps(ctx, g, t.id).length || taskMembers(ctx, g, t.id).length < 2) continue;
      tasks.add(k);
      if (taskActors(ctx, g, t.id).length) out.push({ g, task: t.id });
    }
  return out;
}

/** The folder an agent task is in: its node's in the list's tree, where every item of it is filed (null: the list's
 * top, or a folder gone). */
export function taskFolder(ctx: ListCtx, task: number): number | null {
  const at = (ctx.home.nodes ?? []).find((n) => n.id === `task:${task}`)?.parent ?? null;
  const id = at !== null && at.startsWith("folder:") ? Number(at.slice("folder:".length)) : null;
  return folderById(ctx, id) ? id : null;
}

/** The agent tasks (agentTaskEntries) by the folder each is in (taskFolder; null: the list's top). */
export function agentTasksByFolder(ctx: ListCtx): Map<number | null, { g: Gatherer; task: number }[]> {
  const by = new Map<number | null, { g: Gatherer; task: number }[]>();
  for (const e of agentTaskEntries(ctx)) {
    const at = taskFolder(ctx, e.task);
    if (!by.has(at)) by.set(at, []);
    by.get(at)!.push(e);
  }
  return by;
}

/** An app task with the lead's title already represents that agent. The task card can open its chat directly. */
export function appTaskLeads(ctx: ListCtx, tasksAt: ReturnType<typeof agentTasksByFolder>): Set<Actor> {
  const leads = new Set<Actor>();
  for (const entries of tasksAt.values()) {
    for (const { g, task } of entries) {
      const lead = taskLead(ctx, g, task);
      const role = roleOf(lead?.role ?? lead?.session?.role);
      const name = taskById(ctx, task)?.name;
      if (
        lead &&
        role &&
        (!name || name === actorTitle(lead)) &&
        taskApps(ctx, g, task).some((o) => o.id === role.key && o.app.name === role.app)
      )
        leads.add(lead);
    }
  }
  return leads;
}

/** The list and rail share the same standalone rows and saved and closed counts. */
export function standaloneGroups(ctx: ListCtx, id: number | null, leads: ReadonlySet<Actor>) {
  return boxGroups(ctx, id).flatMap(([name, members]) => {
    const standalone = members.filter(({ a }) => !leads.has(a));
    return standalone.length || (name === "Closed" && closedKids(ctx, id).length) ? [[name, standalone] as const] : [];
  });
}

/** The most pressing of an app's windows' states, said on its line: one waiting on the reader, stopped on an error, with
 * a notice, at work, in the background; none of those: null. */
const PRESSING = ["asking", "error", "notified", "running", "background"];
export function pressing(states: readonly (Status | null)[]): Status | null {
  for (const cls of PRESSING) for (const s of states) if (s && s[0] === cls) return s;
  return null;
}

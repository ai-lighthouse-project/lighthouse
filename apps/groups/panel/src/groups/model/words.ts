// WHAT A MERGE SAYS before it is made (Manage groups' "Merge into…" asks it, ask.ts): the group removed, its actors and
// apps joining the other and sharing context with its actors from their next call -- how many of them are working now
// -- the apps that go with them, or close for the other group's own, its coordinator agent; nothing moves in the list
// (step 35's untie: a group has no place in it), but a folder that starts new actors in it -- and, the home's start
// group, the list's top -- starts them in the other; worked out
// from the home and the server's plan (tree.regroup's `from_group`, with `plan`).
import * as H from "./home";
import type { Actor, Ctx, Gatherer } from "./types";

/** What the words read: the list's derivations' context, and an app's name by its manifest -- and what it does with a
 * group's instance when the group is merged into another (its manifest's `folded`, {from} and {to} in it; "" none). */
export interface Words {
  ctx: Ctx;
  label(app: string): string;
  folded?(app: string): string;
}
/** An app a move takes (the server's plan): its instance, app and title; `joins`, the other group's own it closes for. */
export interface PlanApp {
  id: string;
  app: string;
  title?: string;
  joins?: string;
}
const WORKING = new Set(["Running", "Waiting for you", "Background"]); // groupOf's: working now
export const mvCount = (n: number, one: string, many = one + "s"): string => `${n} ${n === 1 ? one : many}`;
const title = (_w: Words, g: Gatherer) => H.titleOf(g);

/** The apps a move takes, said: "The app Browser goes with it." -- and one that closes for the group `to`'s own of its
 * app (`joins`): "Its Paper news closes because the lab group has its own. It will use that one." */
export function appsLine(w: Words, apps: PlanApp[] | null | undefined, many: boolean, to: Gatherer | null = null) {
  if (!apps || !apps.length) return null;
  const named = (x: PlanApp) => w.label(x.app) + (x.title && x.title !== w.label(x.app) ? ` (${x.title})` : "");
  const going = apps.filter((x) => !x.joins),
    joining = apps.filter((x) => x.joins);
  const list = going.map(named),
    out: string[] = [];
  if (list.length)
    out.push(
      `The ${list.length === 1 ? "app" : "apps"} ${list.length === 1 ? list[0] : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`} ` +
        `${list.length === 1 ? "goes" : "go"} with ${many ? "them" : "it"}.`,
    );
  for (const x of joining)
    out.push(
      `${many ? "Their" : "Its"} ${named(x)} closes because the ${to ? title(w, to) : "other"} group has its own. ` +
        `${many ? "They" : "It"} will use that one.`,
    );
  return out.join(" ");
}
/** How many of `actors` (of group `from`) rebuild their context at their next call, working now. */
export function rebuildLine(ctx: Ctx, from: Gatherer, actors: Actor[]): string {
  const working = actors.filter((a) => WORKING.has(H.groupOf(ctx, from, a))).length,
    one = actors.length === 1;
  if (!working) return `${one ? "It rebuilds its" : "Each rebuilds its"} context when it next runs.`;
  if (one) return "It is working now and will rebuild its context at its next call.";
  return (
    `${mvCount(working, "of them is", "of them are")} working now and will rebuild ${working === 1 ? "its" : "their"} context at the next call.` +
    (working < actors.length ? " The others rebuild when they next run." : "")
  );
}
/** The actors that move (by their channels), by name, when more than one. */
export function moveNames(from: Gatherer, channels: string[]): { shown: string[]; more: number } | null {
  const moving = from.agents.filter((a) => channels.includes(a.channel));
  if (moving.length < 2) return null;
  const shown = moving.slice(0, 6);
  return { shown: shown.map(H.actorTitle), more: moving.length - shown.length };
}
/** The server's plan of a merge (tree.regroup's `from_group` with `plan`): the apps that go, and what becomes of the
 * merged group's coordinator agent -- "joins", `to` having none: it becomes `to`'s; "closed", `to` having one (a group has
 * one at most): it is closed; none, it has none. */
export interface MergePlan {
  apps: PlanApp[];
}
/** The folders whose group setting is `from` (what starts in them joins it), said as starting in `to` once it is merged:
 * "The folder Lab starts new actors in Paper from now on." -- named up to three, else counted; none: null. */
export function settingsLine(w: Words, from: Gatherer, to: Gatherer): string | null {
  const names = H.treeOf(w.ctx)
    .folders.filter((f) => f.group === from.name)
    .map((f) => f.name)
    .sort((x, y) => x.toLowerCase().localeCompare(y.toLowerCase()));
  if (!names.length) return null;
  const one = names.length === 1;
  if (names.length > 3)
    return `${names.length} folders that start new agents in ${title(w, from)} start them in ${title(w, to)} from now on.`;
  const list = one ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `The ${one ? "folder" : "folders"} ${list} ${one ? "starts" : "start"} new agents in ${title(w, to)} from now on.`;
}
/** What "Merge into…" says of group `from` merged into `to` (`plan`): `from` removed, its actors and apps joining `to`,
 * sharing context with its actors from their next call, who of them rebuilds now; the apps; that nothing moves in the
 * list; its coordinator agent; its history kept. */
export function mergeIntoLines(w: Words, from: Gatherer, to: Gatherer, plan: MergePlan): string[] {
  const actors = from.agents.filter((a) => !H.isCoordinator(a)),
    n = actors.length,
    others = to.agents.filter((a) => !H.isCoordinator(a)).length;
  const apps = plan.apps.length;
  const joining = [...(n ? [mvCount(n, "agent")] : []), ...(apps ? [mvCount(apps, "app")] : [])].join(" and ");
  const one = n + apps === 1;
  const lines = [
    `${title(w, from)} will be removed.` +
      (joining
        ? ` Its ${joining} ${one ? "joins" : "join"} ${title(w, to)} and ${one ? "shares" : "share"} context with its ` +
          `${mvCount(others, "agent")} from ${one ? "its" : "their"} next call.`
        : ` It has no agents to join ${title(w, to)}.`),
  ];
  if (n) lines.push(rebuildLine(w.ctx, from, actors));
  const folded = (app: string) => (w.folded ? w.folded(app) : "");
  const appsSaid = appsLine(
    w,
    plan.apps.filter((x) => !folded(x.app)),
    true,
    to,
  );
  if (appsSaid) lines.push(appsSaid);
  for (const app of [...new Set(plan.apps.map((x) => x.app))].filter(folded))
    // as each app says it carries its own
    lines.push(
      folded(app)
        .replace(/\{from\}/g, title(w, from))
        .replace(/\{to\}/g, title(w, to)),
    );
  lines.push("Nothing moves in the list: each agent and app stays where it is filed.");
  const settled = settingsLine(w, from, to);
  if (settled) lines.push(settled);
  if (w.ctx.home.start_group === from.name)
    lines.push(`New agents from the list's top start in ${title(w, to)} from now on.`);
  lines.push("Its agents' history stays as it is.");
  return lines;
}

// TASKS (the list's tree, list.ts's `tasks`: {tasks: [{id, name}], tasked: {item: task id}}): what the reader works with
// at once -- actors and apps alike, its ITEMS: an actor by its channel, an app's instance by "app:<its id>" -- one row in
// the list, its LEAD's state at its left; every item of one is of one group (step 35: a task's group is its items'). An
// item in none is a task of its own. Within a task every agent is attached to every app (task_links.py).
import { listViews } from "./list";
import { firstLine, plural } from "../format";
import { APP, appItem, isApp } from "./keys";
import { appStatusOf, groupOf, LEAD_RANK, NOTIFIED, rankOf, statusOf } from "./status";
import { appFolder, filedAs, folderOf } from "./tree";
import type { Actor, ActorOf, AppItem, AppManifest, Ctx, Group, Status, Task, Tasks } from "./types";

export const tasksOf = (ctx: Ctx): Tasks => listViews(ctx.home).tasks;
/** The channel the actor is in its task as (its own, or the one it was started under); null: none. */
export function taskedAs(ctx: Ctx, a: Actor): string | null {
  const t = tasksOf(ctx).tasked;
  return a.channel in t
    ? a.channel
    : a.session && a.session.started_as && a.session.started_as in t
      ? a.session.started_as
      : null;
}
// Each task by its id, and each group's actors by the task each is in: made once for a tree's tasks (listViews makes
// them once for each `nodes` and `items`) and a group's `agents` as they are -- a home's change makes new ones of
// whatever it changes -- not found again for every row drawn: each row asking every actor's task (taskMembers) made a
// list's draw O(rows x actors x tasks), 120 ms of a draw with making_ag's 553 closed actors listed.
const tasksById = new WeakMap<Tasks, Map<number, Task>>();
const membersByTask = new WeakMap<Tasks, WeakMap<readonly Actor[], Map<number, Actor[]>>>();
export function taskById(ctx: Ctx, id: number | null | undefined): Task | null {
  if (id === null || id === undefined) return null;
  const tasks = tasksOf(ctx);
  let byId = tasksById.get(tasks);
  if (!byId) {
    byId = new Map();
    for (const t of tasks.tasks) if (!byId.has(t.id)) byId.set(t.id, t);
    tasksById.set(tasks, byId);
  }
  return byId.get(id) ?? null;
}
/** The task an actor is in; null: none (a task of its own). */
export function taskOf(ctx: Ctx, a: Actor): number | null {
  const at = taskedAs(ctx, a),
    id = at ? tasksOf(ctx).tasked[at] : null;
  return taskById(ctx, id) ? id : null;
}
/** The task an app's instance is in; null: none. */
export function appTaskOf(ctx: Ctx, id: string): number | null {
  const t = tasksOf(ctx).tasked[appItem(id)];
  return t !== undefined && taskById(ctx, t) ? t : null;
}
export const actorOf = <G extends Group>(g: G, c: string): ActorOf<G> | null =>
  (g.agents as ActorOf<G>[]).find((x) => x.channel === c) || null;
/** An open instance of a gatherer's app, by its id; null: none open. */
export const appInfo = <O extends AppItem>(ctx: Ctx<Group, O>, gname: string, id: string): O | null =>
  ctx.apps(gname).find((o) => o.id === id) || null;
/** The task an item (an actor's channel, or an app's "app:<id>") is in; null: none. */
export function itemTaskOf(ctx: Ctx, g: Group, k: string): number | null {
  if (isApp(k)) return appTaskOf(ctx, k.slice(APP.length));
  const a = actorOf(g, k);
  return a ? taskOf(ctx, a) : null;
}
/** An item as the server keeps it: an actor by the channel it is in its task as, or filed as. */
export function keptAs(ctx: Ctx, g: Group, k: string): string {
  if (isApp(k)) return k;
  const a = actorOf(g, k);
  return a ? taskedAs(ctx, a) || filedAs(ctx, a) || a.channel : k;
}
/** A task's actors, as its group lists them (a copy: the caller's to sort). */
export function taskMembers<G extends Group>(ctx: Ctx, g: G, id: number): ActorOf<G>[] {
  if (typeof id !== "number") return (g.agents as ActorOf<G>[]).filter((a) => taskOf(ctx, a) === id);
  const tasks = tasksOf(ctx),
    agents = g.agents as readonly Actor[];
  let byGroup = membersByTask.get(tasks);
  if (!byGroup) membersByTask.set(tasks, (byGroup = new WeakMap()));
  let byTask = byGroup.get(agents);
  if (!byTask) {
    byTask = new Map();
    for (const a of agents) {
      const t = taskOf(ctx, a);
      if (t === null) continue;
      const list = byTask.get(t);
      if (list) list.push(a);
      else byTask.set(t, [a]);
    }
    byGroup.set(agents, byTask);
  }
  return [...((byTask.get(id) ?? []) as ActorOf<G>[])];
}
/** A task's actors not closed: the one waiting on the reader first, then one stopped on an error, at work, done, the
 * latest used. */
export function taskActors<G extends Group>(ctx: Ctx, g: G, id: number): ActorOf<G>[] {
  return taskMembers(ctx, g, id)
    .filter((a) => rankOf(ctx, g, a) < 9)
    .sort((x, y) => rankOf(ctx, g, x) - rankOf(ctx, g, y) || (y.last || 0) - (x.last || 0));
}
/** Its LEAD, whose state its row says: the first of them -- none open, the latest used of all. */
export const taskLead = <G extends Group>(ctx: Ctx, g: G, id: number): ActorOf<G> | null =>
  taskActors(ctx, g, id)[0] || taskMembers(ctx, g, id).sort((x, y) => (y.last || 0) - (x.last || 0))[0] || null;
/** A task's apps, as they were opened: those shown (`hasPanel`) -- an agent's own executor, with no panel, is its task's
 * all the same, only not one of its items shown, said or carried along by the list. */
export const taskApps = <O extends AppItem>(ctx: Ctx<Group, O>, g: Group, id: number): O[] =>
  ctx.apps(g.name).filter((o) => appTaskOf(ctx, o.id) === id && hasPanel(o.app));
/** Its items: its actors' channels, then its apps' (those open). */
export const taskItems = (ctx: Ctx, g: Group, id: number): string[] => [
  ...taskMembers(ctx, g, id).map((a) => a.channel),
  ...taskApps(ctx, g, id).map((o) => appItem(o.id)),
];
/** A task's state, as its row says it: its most pressing item's -- its lead actor's, or a notification of one of its
 * apps, where that ranks first -- else, of apps only, "Apps"; nothing in it, closed. */
export function taskStatus(ctx: Ctx, g: Group, id: number): Status {
  const lead = taskLead(ctx, g, id),
    apps = taskApps(ctx, g, id),
    told = apps.some((o) => appStatusOf(ctx, g.name, o.id));
  if (told && !(lead && (LEAD_RANK[groupOf(ctx, g, lead)] ?? 9) < LEAD_RANK.Notification)) return NOTIFIED;
  return lead ? statusOf(ctx, lead) : apps.length ? ["idle", "Apps"] : ["closed", "Closed"];
}

/** An actor as named: its name, else its last request's first line, else that it has none. */
export const actorTitle = (a: Actor): string =>
  (a.name && a.name.text) || (a.last_user_message ? firstLine(a.last_user_message, 120) : "No message yet");
/** Whether an app's instance works in no folder of the user's: only in its app's agents' own (the platform's
 * `agentWorkspace`, `<home>/apps/<app>/agent`), where an app started with an agent and no folder is put. */
export const inAgentsOwn = (o: AppItem): boolean =>
  !!o.folder && o.folder.replace(/\/+$/, "").endsWith(`/apps/${o.app.name}/agent`);
/** What an app shows, as a name: none when it is only its group's (a group's Notes shows the group's notebook), or
 * only its agents' own folder's ("agent": what an app that titles itself by its folder says there). */
export const appSays = (o: AppItem): string =>
  o.title && o.title !== o.group && !(o.title === "agent" && inAgentsOwn(o)) ? o.title : "";
/** An app as said: the user's name for it, else its kind and what it shows. */
export const appTitle = (o: AppItem): string => o.name || (appSays(o) ? `${o.app.label} · ${appSays(o)}` : o.app.label);
/** In its row and card: its name, else what it shows, else its kind (its face says the kind). */
export const appShown = (o: AppItem): string => o.name || appSays(o) || o.app.label;
/** A task's name: the reader's, else its lead actor's, else its first app's. */
export function taskName(ctx: Ctx, g: Group, t: Task): string {
  if (t.name) return t.name;
  const lead = taskLead(ctx, g, t.id),
    o = lead ? null : taskApps(ctx, g, t.id)[0];
  return lead ? actorTitle(lead) : o ? appTitle(o) : "A task";
}
/** What a task holds, in words: "2 actors, 1 app"; nothing, "". */
export function taskWhat(ctx: Ctx, g: Group, id: number): string {
  const all = taskMembers(ctx, g, id),
    apps = taskApps(ctx, g, id);
  return [all.length ? plural(all.length, "actor") : null, apps.length ? plural(apps.length, "app") : null]
    .filter(Boolean)
    .join(", ");
}

/** An app the list, the rail and a tab's map show an instance of (DESIGN.md, step 25.3): one drawn in a panel of its
 * own -- not one in a place of the screen's own (its slot, a first party app's: there always), nor one with no
 * `[panel]` (the executor, any app with none: still its task's and its agent's, only not shown). */
export const hasPanel = (app: AppManifest | null | undefined): boolean =>
  !!app && (app.slot || "panel") === "panel" && app.panel !== null;
/** The one actor a task shows, where it shows nothing else -- its apps with no panel not shown (`hasPanel`: an agent
 * and its own executor, every agent started since step 25) -- drawn as that actor alone, not as a task; null: it shows
 * more, or none. */
export function soleActor<G extends Group>(ctx: Ctx, g: G, id: number): ActorOf<G> | null {
  const all = taskMembers(ctx, g, id);
  return all.length === 1 && !taskApps(ctx, g, id).length ? all[0] : null;
}

/** An app every agent of its group may use (its manifest's access "group"): in no task, ever. */
export const groupApp = (app: AppManifest | null | undefined): boolean => !!app && app.access === "group";
/** What adding an app to an actor or a task does (app_policy.py, as the user chose it on the Apps page): "join", put in
 * its task; "folder", opened at its directory; "no", not offered. A server older than the choice: a group app's "no",
 * another's "join". */
export const onTask = (app: AppManifest | null | undefined): string =>
  !app ? "no" : app.on_task || (groupApp(app) ? "no" : "join");
/** An item that is an app's instance whose app doesn't join tasks: not put in one by dragging, either way. */
export const keptOut = (ctx: Ctx, g: Group, k: string): boolean =>
  isApp(k) && onTask(appInfo(ctx, g.name, k.slice(APP.length))?.app) !== "join";

/** What is dragged, with every item of the tasks it is of: what goes into a folder, so no task is split across two --
 * its actors, and each app window in it as the home's tree has it, one with no panel (an agent's own executor) or not
 * read yet too (filed without them, the platform takes the rest out of the task: step 35's tree.move). */
export const withTasks = (ctx: Ctx, g: Group, cs: string[]): string[] => {
  const tasked = tasksOf(ctx).tasked;
  return [
    ...new Set(
      cs.flatMap((c) => {
        const t = itemTaskOf(ctx, g, c);
        if (t === null) return [c];
        const apps = Object.keys(tasked).filter((k) => isApp(k) && tasked[k] === t);
        return [...taskMembers(ctx, g, t).map((a) => a.channel), ...apps];
      }),
    ),
  ];
};
/** The folder an item of `g` is in (null: the top). */
export function itemFolder(ctx: Ctx, g: Group, c: string): number | null {
  if (isApp(c)) return appFolder(ctx, c.slice(APP.length));
  const a = actorOf(g, c);
  return a ? folderOf(ctx, a) : null;
}

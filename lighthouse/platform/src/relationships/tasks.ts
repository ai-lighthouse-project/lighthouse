// TASKS (application_layer/server/tasks.py): what the reader works with at once -- actors and apps alike, its ITEMS --
// one row in the list, opened as one layout. An item is an actor, by its channel, or an app's instance, by "app:<its
// id>" (`appItem`); each is in one task at most, and one in none is a task of its own, needing no row here. A task is
// a LEAF: it holds items, not folders; where it is in the list's tree is where its actors are filed (folders/), each
// actor put in one joining it filed where the task is. Within a task every agent is attached to every app
// (task_links.ts: joining one attaches, leaving it detaches). Kept in the platform's own database (<home>/lighthouse.db),
// so every platform on this home shows the same ones.
//
// Kept as the tree's nodes (tree/nodes.ts, since step 15b's 2c): each task a node "task:<id>" -- its number never used
// again, its name what the list calls it ("": named by what is in it, the page's: its lead actor's name, else its app's),
// under the node where its items are -- and each item in one under it, put there in order (the first its lead).
// `stored()` gives them as the tables before did: {gatherer: {tasks: [{id, name}], tasked: {item: task id}}}, a task's
// gatherer the group above it. Table `tasks_grouped`, one row per gatherer whose items sharing an app were made one
// task, once (`group`): what was kept before apps were items.
//
// `add` puts items in the task another item is in -- one in none, a task made of them all; `takeOut` takes them out.
// A task left with one item, or none, is gone: its last item a task of its own again.
//
// (DESIGN.md step 44) Table `tasks_left`: the items taken out of a task as tasks became an app's record of its own agents
// alone -- written once for a group, by that migration (task_links.ts's `ownOnly`, `note`; `tasks_own_only` marks the
// group done), and only read after -- each by the task it was in: what a screen tab keeping that task's key (each
// browser's own, in its storage: the page's features/layout/) shows in its place once the task is gone or smaller
// (`left`, sent with the list's tree).
import { DROP, has, type Store } from "../shared/store.ts";
import { cut, oneLine, quoted, textOf } from "../shared/text.ts";
import { sortedStrings } from "../shared/order.ts";
import { TaskError } from "./errors.ts";
import { AppAgents } from "./tree/app_agents.ts";
import {
  groupNode,
  kindOf,
  type Nodes,
  nodesOf,
  numberOf,
  type Snapshot,
  taskNode,
  type Writer,
} from "./tree/nodes.ts";

export const OWNER = "relationships";
export const TASK_CHARS = 80; // the longest name a task takes
export const APP = "app:"; // an app's instance, as an item: APP + its id
export const TABLES = ["tasks_grouped", "tasks_left", "tasks_own_only"];

export function appItem(instanceId: string): string {
  return APP + String(instanceId);
}

/** The instance's id an item is, "app:<id>"; null: an actor's channel. */
export function appOf(item: string): string | null {
  return String(item).startsWith(APP) ? String(item).slice(APP.length) : null;
}

const GROUPED = `CREATE TABLE IF NOT EXISTS tasks_grouped (
    group_name TEXT PRIMARY KEY,
    at         TEXT NOT NULL
)`;

const LEFT = `CREATE TABLE IF NOT EXISTS tasks_left (
    group_name TEXT NOT NULL,
    task       INTEGER NOT NULL,
    item       TEXT NOT NULL,
    at         TEXT NOT NULL,
    PRIMARY KEY (group_name, task, item)
)`;

const OWN_ONLY = `CREATE TABLE IF NOT EXISTS tasks_own_only (
    group_name TEXT PRIMARY KEY,
    at         TEXT NOT NULL
)`;

/** {tasks: [{id, name}] (oldest first), tasked: {item: task id}} */
export type GroupTasks = { tasks: { id: number; name: string }[]; tasked: Record<string, number> };

/** `text` as a task's name: its spaces made one, trimmed, at most TASK_CHARS long. TaskError for none -- but with
 * `none`, "": named by what is in it. */
export function taskName(text: unknown, none = false): string {
  const name = cut(oneLine(textOf(text)), TASK_CHARS).trim();
  if (!name && !none) throw new TaskError("a task needs a name");
  return name;
}

function channelsOf(channels: Iterable<unknown>): string[] {
  return [...new Set([...channels].map((c) => textOf(c).trim()))].filter((c) => c);
}

/** {gatherer: {tasks, tasked}} as the tree `s` has them: each task's under its group (its node's `grp`: S2 of step
 * 35's untie -- a task is of one group, its items', wherever it is filed), its items in order. */
export function tasksOf(s: Snapshot): Record<string, GroupTasks> {
  const found: Record<string, GroupTasks> = {};
  const tasks = [...s.nodes.values()]
    .filter((n) => n.kind === "task" && n.grp)
    .sort((a, b) => (numberOf(a.id) as number) - (numberOf(b.id) as number));
  for (const n of tasks)
    (found[n.grp as string] ??= { tasks: [], tasked: {} }).tasks.push({
      id: numberOf(n.id) as number,
      name: n.name,
    });
  for (const i of s.items.values())
    if (kindOf(i.node) === "task") {
      const g = s.nodes.get(i.node)?.grp ?? null;
      if (g) (found[g] ??= { tasks: [], tasked: {} }).tasked[i.item] = numberOf(i.node) as number;
    }
  return found;
}

export class Tasks {
  private store: Store;
  private nodes: Nodes;
  private clock: () => number;
  /** (DESIGN.md 44.8) the App agents folder, where the task of an agent an app makes is filed as the app makes it */
  readonly appAgents: AppAgents;

  constructor(store: Store, now: () => number) {
    this.store = store;
    this.clock = now;
    this.nodes = nodesOf(store, now);
    this.appAgents = new AppAgents(store, now);
    // the other group's own items were grouped, or not, on their own
    store.declare({ name: "tasks_grouped", owner: OWNER, statements: [GROUPED], merged: DROP });
    store.declare({ name: "tasks_left", owner: OWNER, statements: [LEFT], merged: DROP });
    store.declare({ name: "tasks_own_only", owner: OWNER, statements: [OWN_ONLY], merged: DROP });
  }

  /** Whether the group's tasks were made an app and its own agents alone already (task_links.ts's `ownOnly`: its
   * migration, once). */
  ownOnly(gatherer: string): boolean {
    return this.store.reading(
      (db) =>
        !!db &&
        has(db, "tasks_own_only") &&
        db.prepare("SELECT 1 FROM tasks_own_only WHERE group_name = ?").get(gatherer) !== undefined,
    );
  }

  /** {task number: the items taken out of it} (`takeOut`'s `note`), of every group: a task's number is never used
   * again, so the page finds a tab's task by it. */
  left(): Record<string, string[]> {
    const out: Record<string, string[]> = {};
    for (const r of this.store.reading((db) =>
      db && has(db, "tasks_left")
        ? (db.prepare("SELECT task, item FROM tasks_left ORDER BY task, at, item").all() as {
            task: number;
            item: string;
          }[])
        : [],
    ))
      (out[String(r.task)] ??= []).push(r.item);
    return out;
  }

  /** {gatherer: {tasks: [{id, name}] (oldest first), tasked: {channel: task id}}}, of every gatherer with a task: {}
   * when there is none yet. */
  stored(): Record<string, GroupTasks> {
    return tasksOf(this.nodes.read());
  }

  of(gatherer: string): GroupTasks {
    return this.stored()[gatherer] ?? { tasks: [], tasked: {} };
  }

  /** `fn(w)` in a transaction of its own, rolled back if it throws; then the tasks left with fewer than two items gone
   * (Writer's `tidyTasks`). While the untie waits too (nodes.ts's `evenWaiting`): an agent's own executor, an app's
   * agent, put in its task keep the user's work going, and a task is the same tied or not. */
  private change<T>(gatherer: string, fn: (w: Writer) => T): T {
    if (!gatherer) throw new TaskError("which gatherer?");
    return this.nodes.change(
      (w) => {
        const got = fn(w);
        w.tidyTasks();
        return got;
      },
      TABLES,
      { evenWaiting: true },
    );
  }

  /** Task `tid` of `gatherer` in `w`: its node; null for none there. */
  private taskIn(w: Writer, gatherer: string, tid: number): string | null {
    const id = taskNode(tid);
    const r = w.row(id);
    return r && r.kind === "task" && r.grp === gatherer ? id : null;
  }

  /** The task `item` of `gatherer` is in, in `w`: its node; null for none. */
  private taskOfIn(w: Writer, gatherer: string, item: string): string | null {
    const row = w.item(item);
    return row && kindOf(row.node) === "task" && this.taskIn(w, gatherer, numberOf(row.node) as number)
      ? row.node
      : null;
  }

  /** A new task of `gatherer`, named `name`, where `lead` is filed (the list's top where it is in no folder) -> its
   * node. */
  private made(w: Writer, gatherer: string, lead: string, name: string): string {
    const row = w.item(lead);
    // (kept tied still, the untie waiting: one at its group's top under its group's node, which the untie makes a folder)
    const top = w.tied() && !gatherer.startsWith("self:") ? groupNode(gatherer) : null;
    const place = row && ["folder", "group"].includes(kindOf(row.node) ?? "") && w.row(row.node) ? row.node : top;
    const id = taskNode(w.next("task"));
    w.put(id, { kind: "task", parent: place, name, at: w.at, grp: gatherer });
    return id;
  }

  /** The items `channels` put in the task the item `to` is in (each out of any other it was in), where that task
   * is -> its id. `to` in none: a task made of it and them, where `to` is, called `name` (none: named by what is in
   * it). TaskError for no item to add. */
  add(gatherer: string, to: unknown, channels: Iterable<unknown>, name: unknown = null): number {
    const lead = textOf(to).trim();
    const items = channelsOf(channels).filter((c) => c !== lead);
    if (!lead || !items.length)
      throw new TaskError("which agents or apps? `to`, one, and `items`, those to put in its task");
    return this.change(gatherer, (w) => {
      let task = this.taskOfIn(w, gatherer, lead);
      if (!task) {
        task = this.made(w, gatherer, lead, taskName(name, true));
        items.unshift(lead);
      }
      for (const c of items) w.putItem(c, task);
      return numberOf(task) as number;
    });
  }

  /** The items `channels` out of the task each is in, where the task is: each a task of its own again (and the
   * task's last one too). */
  takeOut(gatherer: string, channels: Iterable<unknown>): void {
    const items = channelsOf(channels);
    if (!items.length) throw new TaskError("which agents or apps?");
    this.takeOutNoting(gatherer, items, []);
  }

  /** (DESIGN.md step 44) The group's tasks made an app and its own agents alone, once (task_links.ts's `ownOnly`):
   * `items` taken out (`takeOut`), those of `note` kept as left by the task they were in (`left`), the group marked done
   * -- in one transaction. Done already: nothing (false). */
  migrateOwnOnly(gatherer: string, items: readonly string[], note: readonly string[]): boolean {
    if (this.ownOnly(gatherer)) return false;
    if (!items.length) {
      // (nothing to take out: the group marked done alone, its tree unchanged -- no change to tell)
      this.store.transaction(OWNER, ["tasks_own_only"], (db) =>
        db
          .prepare("INSERT OR IGNORE INTO tasks_own_only (group_name, at) VALUES (?, ?)")
          .run(gatherer, new Date(this.clock() * 1000).toISOString()),
      );
      return true;
    }
    this.takeOutNoting(gatherer, channelsOf(items), note, true);
    return true;
  }

  private takeOutNoting(gatherer: string, items: string[], note: readonly string[], mark = false): void {
    const noted = new Set(note);
    this.change(gatherer, (w) => {
      if (mark) {
        if (w.db.prepare("SELECT 1 FROM tasks_own_only WHERE group_name = ?").get(gatherer)) return;
        w.db.prepare("INSERT INTO tasks_own_only (group_name, at) VALUES (?, ?)").run(gatherer, w.at);
      }
      for (const c of items) {
        const task = this.taskOfIn(w, gatherer, c);
        if (!task) continue;
        if (noted.has(c))
          w.db
            .prepare("INSERT OR IGNORE INTO tasks_left (group_name, task, item, at) VALUES (?, ?, ?, ?)")
            .run(gatherer, numberOf(task) as number, c, w.at);
        w.leave(c, w.row(task)?.parent ?? null);
      }
    });
  }

  /** Task `tid` called `to` -- "" (spaces only too): named by what is in it again, as one is that was never named.
   * TaskError for no such task. */
  rename(gatherer: string, tid: unknown, to: unknown): void {
    const name = taskName(to, true);
    this.change(gatherer, (w) => {
      const id = typeof tid === "boolean" ? Number(tid) : tid;
      const n = typeof id === "number" ? id : typeof id === "string" && /^\d+$/.test(id.trim()) ? Number(id) : null;
      const task = n === null ? null : this.taskIn(w, gatherer, n);
      if (!task) throw new TaskError(`no task ${shown(tid)} in ${gatherer}`);
      w.put(task, { name });
    });
  }

  /** Task `tid`'s items, as they were put in it, the first put in first. */
  members(gatherer: string, tid: number): string[] {
    return Object.entries(this.of(gatherer).tasked)
      .filter(([, t]) => t === tid)
      .map(([c]) => c);
  }

  taskOf(gatherer: string, item: string): number | null {
    return this.of(gatherer).tasked[item] ?? null;
  }

  /** Of `channels` (the names one actor is known by), the one the tree keeps an item of -- filed in a folder, or in a
   * task -- else the first: as `add`'s `to`, a task made of it is made where it is filed. */
  keptAs(channels: readonly string[]): string {
    const items = this.nodes.read().items;
    return channels.find((c) => items.has(c)) ?? channels[0];
  }

  /** Whether the gatherer's items sharing an app were made one task already (`group`). */
  grouped(gatherer: string): boolean {
    return this.store.reading(
      (db) =>
        !!db &&
        has(db, "tasks_grouped") &&
        db.prepare("SELECT 1 FROM tasks_grouped WHERE group_name = ?").get(gatherer) !== undefined,
    );
  }

  /** Once for a gatherer (`tasks_grouped`): the items each of `links` holds -- an app's instance and the agents
   * attached to it -- made one task, with those in a task with any of them: the oldest such task, else a new one named
   * by what is in it -> the tasks made or grown. What was kept before apps were items: an app is in the task of the
   * actors working with it, and actors sharing an app in one. Done already: nothing ([]). */
  group(gatherer: string, links: Iterable<Iterable<unknown>>): number[] {
    const linked = [...links].map((l) => channelsOf(l));
    return this.change(gatherer, (w) => {
      if (w.db.prepare("SELECT 1 FROM tasks_grouped WHERE group_name = ?").get(gatherer)) return [];
      w.db.prepare("INSERT INTO tasks_grouped (group_name, at) VALUES (?, ?)").run(gatherer, w.at);
      const up = new Map<string, string>();
      const top = (x: string): string => {
        while ((up.get(x) ?? x) !== x) x = up.get(x) as string;
        return x;
      };
      const join = (x: string, y: string) => {
        x = top(x);
        y = top(y);
        if (x !== y) up.set(y, x);
      };
      const was = new Map(Object.entries(tasksOf(w.snapshot())[gatherer]?.tasked ?? {}));
      const byTask = new Map<number, string[]>();
      for (const [c, tid] of was) {
        if (!byTask.has(tid)) byTask.set(tid, []);
        (byTask.get(tid) as string[]).push(c);
      }
      const seen = new Set(was.keys());
      for (const items of [...byTask.values(), ...linked]) {
        for (const x of items) seen.add(x);
        for (const x of items.slice(1)) join(items[0], x);
      }
      const groups = new Map<string, string[]>();
      for (const x of seen) {
        const t = top(x);
        if (!groups.has(t)) groups.set(t, []);
        (groups.get(t) as string[]).push(x);
      }
      const grown: number[] = [];
      for (const items of groups.values()) {
        const tids = [...new Set(items.filter((x) => was.has(x)).map((x) => was.get(x) as number))].sort(
          (a, b) => a - b,
        );
        if (items.length < 2 || (tids.length === 1 && items.every((x) => was.has(x)))) continue; // alone, or one task
        const sorted = sortedStrings(items);
        const task = tids.length ? taskNode(tids[0]) : this.made(w, gatherer, sorted[0], "");
        for (const x of sorted) w.putItem(x, task);
        grown.push(numberOf(task) as number);
      }
      return grown;
    });
  }
}

/** A task's id as a refusal names it (Python's f-string of what was given). */
function shown(tid: unknown): string {
  if (tid === null || tid === undefined) return "None";
  return typeof tid === "string" ? tid : quoted(tid);
}

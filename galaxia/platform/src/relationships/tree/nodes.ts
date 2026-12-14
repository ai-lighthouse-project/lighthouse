// The list's tree as galaxia.db keeps it (DESIGN.md, step 15b, 2c): one table of NODES -- the folders, the groups,
// the tasks -- and one of ITEMS, each actor or app window and the node it is under, in place of the ten tables the
// folders in groups, the folders of groups, the groups placed in another's folder, the tasks, the groups' titles and
// the hidden marks were each kept in (schema version 1; `migrate` carries them over once, and leaves them, unread).
//
//     nodes         id       "folder:<n>", "task:<n>", "group:<name>" (an actor on its own's: "group:self:<channel>"),
//                            or "all", the list's top
//                   kind     folder | task | group | all
//                   parent   the node it is in; NULL: the list's top
//                   name     a folder's or task's name; a group's title ("": its own)
//                   hidden   "hidden" | "shown"; NULL: as its activity has it
//                   closed   when a folder was closed; NULL: open
//                   at       when it was made, or last put where it is
//                   changed  a group's: when what it holds of the list last changed (seconds)
//                   grp      (step 35) a folder's or a group's GROUP SETTING, the group what starts in it gets: a
//                            group's name, or "self:" (on its own); NULL: unset -- a folder's, its parent's; a group's,
//                            its own (`startGroup`)
//                   pos      (S2) a folder's KEPT PLACE among the folders beside it: those with one first, by it, then
//                            those with none by name. The untie gives one to the folders it makes of groups' boxes and
//                            to those beside them, so the list keeps the boxes' order (untie.ts); never changed after
//     items         item     an actor, by its channel (or the one the platform started it under), or an app window,
//                            "app:<instance id>"
//                   node     the node it is under (none: its group's top)
//                   at       when it was put there
//     node_numbers  the highest number each kind has had, gone or not: one is never used again
//     groups        (S2) name, title (the reader's for a group; "": its own name shown), became (the folder the untie
//                   made of its box: only for the page to carry the reader's folded folders over, once)
//     untie_pending (S2) a row while the untie (untie.ts) is still to be done
//
// A group is a node whether it has a row or not: "group:<name>" with none is at the list's top, untitled, hidden as its
// activity has it. (Step 35) What starts in a node gets the nearest group setting at or above it -- a group's own name
// where its own is unset -- else the list's top's (the home's start group, `[start] group`): `startGroup`. A folder's or task's GROUP is the nearest group above it (`groupOf`); a folder with none above it
// is a folder of groups. A task is a leaf: its items are under it, and it is where they all are. An actor's group is
// the agent layer's (an app window's, its instance's): one under a node of another group is read as at its own
// group's top.
//
// What the agent layer tells of (shared/store.ts's moveActors, mergeGroup, discardActor) reaches the tree as the
// tables it replaces said: actors moved to another group leave their folders -- at the new group's top, groups.ts
// files them after -- and a task with any of them goes whole, its others leaving it; a group merged away, its actors
// out of its folders, its tasks at the other group's top, its own row (title, hidden mark, where it was filed among
// the folders of groups) gone, its folders and apps left for groups.ts's `merge` to carry; an actor discarded, gone.
// After each, a task left with fewer than two items is gone, its last item where the task was (`tidyTasks`).
import fs from "node:fs";
import path from "node:path";
import type { SqlDb } from "../../shared/store.ts";
import { columns, has, type Store } from "../../shared/store.ts";
import { isoUtc } from "../../shared/clock.ts";
import { FolderError } from "../errors.ts";
import { type Members, overAfter, pauseForRehearsal, untie, type Untied } from "./untie.ts";
import { migrate, toUntie, withGroups } from "./migrations.ts";

export const OWNER = "relationships";
export const TABLES = ["nodes", "items", "node_numbers", "groups", "untie_pending", "actor_placements"];
/** galaxia.db's version with the tree as nodes */
export const VERSION = 2;
/** (step 35) galaxia.db's version with the nodes' group settings (`grp`) */
export const GROUPS_VERSION = 3;
/** (step 35's untie, S2) galaxia.db's version with the groups' titles in a table of their own (`groups`) and, on a
 * file from before, the untie still to be done (`untie_pending`: untie.ts) */
export const UNTIE_VERSION = 4;
/** the copy of galaxia.db taken right before the untie is done, beside it */
export const UNTIE_BACKUP = ".untie-backup";
/** a group setting for on its own: what starts there shares context with no one */
export const ALONE = "self:";

export const ALL = "all";
export const FOLDER_NODE = "folder:";
export const TASK_NODE = "task:";
export const GROUP_NODE = "group:";
/** an app window, as an item */
export const APP_ITEM = "app:";

export type Kind = "folder" | "task" | "group" | "all";
export type NodeRow = {
  id: string;
  kind: Kind;
  parent: string | null;
  name: string;
  hidden: string | null;
  closed: string | null;
  at: string;
  changed: number | null;
  /** (step 35) its group setting: a group's name, ALONE, or null (unset) */
  grp: string | null;
  /** (S2) a folder's kept place among the folders beside it; none (null, or absent): by name, after those with one */
  pos?: number | null;
};
export type ItemRow = { item: string; node: string; at: string };

export const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS nodes (
    id      TEXT PRIMARY KEY,
    kind    TEXT NOT NULL,
    parent  TEXT,
    name    TEXT NOT NULL DEFAULT '',
    hidden  TEXT,
    closed  TEXT,
    at      TEXT NOT NULL,
    changed REAL,
    grp     TEXT,
    pos     INTEGER
)`,
  "CREATE INDEX IF NOT EXISTS nodes_parent ON nodes (parent)",
  `CREATE TABLE IF NOT EXISTS items (
    item TEXT PRIMARY KEY,
    node TEXT NOT NULL,
    at   TEXT NOT NULL
)`,
  "CREATE INDEX IF NOT EXISTS items_node ON items (node)",
  `CREATE TABLE IF NOT EXISTS node_numbers (
    kind TEXT PRIMARY KEY,
    last INTEGER NOT NULL
)`,
  `CREATE TABLE IF NOT EXISTS groups (
    name   TEXT PRIMARY KEY,
    title  TEXT NOT NULL DEFAULT '',
    became TEXT
)`,
  "CREATE TABLE IF NOT EXISTS untie_pending (since TEXT NOT NULL)",
];

export const folderNode = (n: number): string => FOLDER_NODE + n;
export const taskNode = (n: number): string => TASK_NODE + n;
export const groupNode = (name: string): string => GROUP_NODE + name;

/** The kind a node's id says; null: not a node's. */
export function kindOf(id: string | null | undefined): Kind | null {
  if (!id) return null;
  if (id === ALL) return "all";
  if (id.startsWith(GROUP_NODE)) return "group";
  if (/^folder:\d+$/.test(id)) return "folder";
  if (/^task:\d+$/.test(id)) return "task";
  return null;
}

/** A folder's or task's number; null for another node. */
export function numberOf(id: string | null | undefined): number | null {
  const m = /^(?:folder|task):(\d+)$/.exec(id ?? "");
  return m ? Number(m[1]) : null;
}

/** A group's name, from its node's id; null for another node. */
export function groupNamed(id: string | null | undefined): string | null {
  return id && id.startsWith(GROUP_NODE) ? id.slice(GROUP_NODE.length) : null;
}

export const isApp = (item: string): boolean => item.startsWith(APP_ITEM);

/** A row for a node with none: a group's, at the list's top, as it is with no row. */
function bare(id: string, at = ""): NodeRow {
  return {
    id,
    kind: kindOf(id) ?? "folder",
    parent: null,
    name: "",
    hidden: null,
    closed: null,
    at,
    changed: null,
    grp: null,
    pos: null,
  };
}

/** The tree, as one read found it. */
export class Snapshot {
  readonly nodes = new Map<string, NodeRow>();
  /** in the order they were put there */
  readonly items = new Map<string, ItemRow>();
  readonly numbers = new Map<string, number>();
  /** (S2) the untie still to be done: the tree kept as before it (untie.ts) */
  tied = false;
  /** (S2) the groups' titles: {group: title} (the `groups` table; titles.ts) */
  readonly titles = new Map<string, string>();
  private kids: Map<string, string[]> | null = null;

  /** The node `id`: its row; a group's with none, as it is with none; null for no such node. */
  node(id: string | null | undefined): NodeRow | null {
    if (!id) return null;
    const row = this.nodes.get(id);
    if (row) return row;
    return kindOf(id) === "group" || id === ALL ? bare(id) : null;
  }

  /** The nearest group at or above node `id` -> its name; null: none (a folder of groups, the top). */
  groupOf(id: string | null | undefined): string | null {
    const seen = new Set<string>();
    let at = id ?? null;
    while (at && !seen.has(at)) {
      seen.add(at);
      const name = groupNamed(at);
      if (name !== null) return name;
      at = this.nodes.get(at)?.parent ?? null;
    }
    return null;
  }

  /** (step 35) The group what starts in node `id` gets (null: the list's top): the nearest group setting at or above
   * it -- a group node's own name where its own is unset; a task's, its parent's -- else `top`, the list's top's (the
   * home's start group). ALONE: on its own. */
  startGroup(id: string | null | undefined, top: string): string {
    const seen = new Set<string>();
    let at = id ?? null;
    while (at && at !== ALL && !seen.has(at)) {
      seen.add(at);
      const set = this.nodes.get(at)?.grp ?? null;
      if (set) return set;
      const name = groupNamed(at);
      if (name !== null) return name;
      at = this.nodes.get(at)?.parent ?? null;
    }
    return top;
  }

  /** The nodes in node `id` (null: at the list's top), as kept. */
  inside(id: string | null): NodeRow[] {
    if (!this.kids) {
      this.kids = new Map();
      for (const n of this.nodes.values()) {
        const k = n.parent ?? "";
        if (!this.kids.has(k)) this.kids.set(k, []);
        (this.kids.get(k) as string[]).push(n.id);
      }
    }
    return (this.kids.get(id ?? "") ?? []).map((k) => this.nodes.get(k) as NodeRow);
  }

  /** The items under node `id`, in the order they were put there. */
  itemsIn(id: string): string[] {
    return [...this.items.values()].filter((i) => i.node === id).map((i) => i.item);
  }

  /** The highest number `kind` has had: of node_numbers, or of a node there. */
  last(kind: "folder" | "task"): number {
    let top = this.numbers.get(kind) ?? 0;
    for (const id of this.nodes.keys()) if (kindOf(id) === kind) top = Math.max(top, numberOf(id) as number);
    return top;
  }
}

/** The tree as `db` has it now; empty while it has none (a database or table not there yet: nothing kept). */
export function snapshotOf(db: SqlDb | null): Snapshot {
  const s = new Snapshot();
  if (!db || !has(db, "nodes")) return s;
  const cols = columns(db, "nodes");
  const grp = cols.includes("grp") ? "grp" : "NULL AS grp"; // (a file before version 3: none set)
  const pos = cols.includes("pos") ? "pos" : "NULL AS pos"; // (one before version 4: none)
  for (const r of db
    .prepare(`SELECT id, kind, parent, name, hidden, closed, at, changed, ${grp}, ${pos} FROM nodes ORDER BY rowid`)
    .all() as NodeRow[])
    s.nodes.set(r.id, {
      ...r,
      changed: r.changed === null ? null : Number(r.changed),
      grp: r.grp ?? null,
      pos: r.pos ?? null,
    });
  if (has(db, "items"))
    for (const r of db.prepare("SELECT item, node, at FROM items ORDER BY at, rowid").all() as ItemRow[])
      s.items.set(r.item, r);
  if (has(db, "node_numbers"))
    for (const r of db.prepare("SELECT kind, last FROM node_numbers").all() as { kind: string; last: number }[])
      s.numbers.set(r.kind, Number(r.last));
  s.tied = has(db, "untie_pending") && db.prepare("SELECT 1 FROM untie_pending LIMIT 1").get() !== undefined;
  if (has(db, "groups"))
    for (const r of db.prepare("SELECT name, title FROM groups WHERE title != ''").all() as {
      name: string;
      title: string;
    }[])
      s.titles.set(r.name, r.title);
  return s;
}

/** The tree changed in `db`'s open transaction, `at` the time each change is kept with. */
export class Writer {
  readonly db: SqlDb;
  readonly at: string;

  constructor(db: SqlDb, at: string) {
    this.db = db;
    this.at = at;
  }

  /** The tree as this transaction has it so far. */
  snapshot(): Snapshot {
    return snapshotOf(this.db);
  }

  /** Whether the tree is kept as before the untie still (S2: written so while it waits, `change`'s `evenWaiting`). */
  tied(): boolean {
    return has(this.db, "untie_pending") && this.db.prepare("SELECT 1 FROM untie_pending LIMIT 1").get() !== undefined;
  }

  /** The next number of `kind` (never one used before) -> it. */
  next(kind: "folder" | "task"): number {
    const n = Math.max(this.snapshot().last(kind), 0) + 1;
    this.counted(kind, n);
    return n;
  }

  /** `kind` has had number `n`: none below it is given again. */
  counted(kind: "folder" | "task", n: number): void {
    this.db
      .prepare(
        "INSERT INTO node_numbers (kind, last) VALUES (?, ?) ON CONFLICT (kind) DO UPDATE SET last = max(last, excluded.last)",
      )
      .run(kind, n);
  }

  /** Node `id`'s row; null for none. */
  row(id: string): NodeRow | null {
    const r = this.db
      .prepare("SELECT id, kind, parent, name, hidden, closed, at, changed, grp, pos FROM nodes WHERE id = ?")
      .get(id) as NodeRow | undefined;
    return r ? { ...r, grp: r.grp ?? null, pos: r.pos ?? null } : null;
  }

  /** Node `id` kept as `row` says, the rest as it was (a group's with no row: made). */
  put(id: string, row: Partial<Omit<NodeRow, "id">>): void {
    const was = this.row(id) ?? bare(id, this.at);
    const n = { ...was, ...row, id };
    this.db
      .prepare(
        "INSERT INTO nodes (id, kind, parent, name, hidden, closed, at, changed, grp, pos) " +
          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) " +
          "ON CONFLICT (id) DO UPDATE SET kind = excluded.kind, parent = excluded.parent, name = excluded.name, " +
          "hidden = excluded.hidden, closed = excluded.closed, at = excluded.at, changed = excluded.changed, " +
          "grp = excluded.grp, pos = excluded.pos",
      )
      .run(
        n.id,
        n.kind,
        n.parent,
        n.name,
        n.hidden,
        n.closed,
        n.at || this.at,
        n.changed,
        n.grp ?? null,
        n.pos ?? null,
      );
    const k = kindOf(id);
    if (k === "folder" || k === "task") this.counted(k, numberOf(id) as number);
  }

  /** Node `id` gone (what is in it: the caller's). */
  drop(id: string): void {
    this.db.prepare("DELETE FROM nodes WHERE id = ?").run(id);
  }

  /** A group's or the top's row gone where it holds nothing a row is for (no place, title, mark, change or group
   * setting). */
  prune(id: string): void {
    const r = this.row(id);
    if (
      r &&
      (r.kind === "group" || r.kind === "all") &&
      !r.parent &&
      !r.name &&
      !r.hidden &&
      r.changed === null &&
      !r.grp
    )
      this.drop(id);
  }

  /** Claim the initial filing once, in the same transaction as the placement. A user move can also
   * claim it while leaving the actor at the top, where it has no item row. */
  claimPlacement(actor: string): boolean {
    return Number(this.db.prepare("INSERT OR IGNORE INTO actor_placements (actor) VALUES (?)").run(actor).changes) > 0;
  }

  /** Item `item`'s row; null: at its group's top. */
  item(item: string): ItemRow | null {
    return (
      (this.db.prepare("SELECT item, node, at FROM items WHERE item = ?").get(item) as ItemRow | undefined) ?? null
    );
  }

  /** Item `item` put under node `node`. */
  putItem(item: string, node: string): void {
    this.db
      .prepare(
        "INSERT INTO items (item, node, at) VALUES (?, ?, ?) " +
          "ON CONFLICT (item) DO UPDATE SET node = excluded.node, at = excluded.at",
      )
      .run(item, node, this.at);
  }

  /** Item `item` at its group's top: its row gone. */
  dropItem(item: string): void {
    this.db.prepare("DELETE FROM items WHERE item = ?").run(item);
  }

  /** Item `item` put where node `place` is: an actor at a group's top keeps no row; an app window keeps its group's
   * (its group's top, as the window was). */
  leave(item: string, place: string | null): void {
    if (!place || (kindOf(place) === "group" && !isApp(item))) this.dropItem(item);
    else this.putItem(item, place);
  }

  /** The items under node `id`, in the order they were put there. */
  itemsIn(id: string): string[] {
    return (
      this.db.prepare("SELECT item FROM items WHERE node = ? ORDER BY at, rowid").all(id) as { item: string }[]
    ).map((r) => r.item);
  }

  /** Task `task` put under node `parent` (null: the list's top), everything in it with it. */
  moveTask(task: string, parent: string | null): void {
    const r = this.row(task);
    if (r && r.parent !== parent) this.put(task, { parent, at: this.at });
  }

  /** Each task left with fewer than two items gone, its last item where the task was. */
  tidyTasks(): void {
    for (const t of this.db
      .prepare(
        "SELECT n.id, n.parent FROM nodes n WHERE n.kind = 'task' AND " +
          "(SELECT count(*) FROM items i WHERE i.node = n.id) < 2",
      )
      .all() as { id: string; parent: string | null }[]) {
      for (const item of this.itemsIn(t.id)) this.leave(item, t.parent);
      this.drop(t.id);
    }
  }
}

/** Node ids as the hidden marks are kept by (the page's keys): a group's name, "folder:<n>", "groups:<n>" (a folder
 * of groups, as the list's coordinator agents name it), "task:<n>", "all". */
export function markedNode(key: string): string {
  if (key === ALL) return ALL;
  const m = /^(folder|groups|task):(\d+)$/.exec(key);
  if (m) return m[1] === "task" ? taskNode(Number(m[2])) : folderNode(Number(m[2]));
  return groupNode(key);
}

/** The key node `id` is marked by (`markedNode`'s other way): since the untie (S2), its own id ("folder:<n>",
 * "task:<n>", "all"). */
export function markKey(s: Snapshot, id: string): string {
  void s;
  const name = groupNamed(id);
  return name !== null ? name : id;
}

/** The tree's tables declared (one a store: `nodesOf`), with what the agent layer's moves, merges and discards do to them (module doc), and the
 * step that carries the tables before them over (`migrate`). `now`: the held clock's seconds. */
const declared = new WeakMap<Store, Nodes>();

/** The store's Nodes (one a store: its tables declared once), on the held clock `now` where one is given. */
export function nodesOf(store: Store, now?: () => number): Nodes {
  let n = declared.get(store);
  if (!n) declared.set(store, (n = new Nodes(store, now ?? (() => Date.now() / 1000))));
  else if (now) n.now = now;
  return n;
}

export class Nodes {
  readonly store: Store;
  /** the held clock's seconds */
  now: () => number;
  /** (S2) what the untie is done with -- each group's members, the home's start group -- as last read (relationships.ts's
   * `untie`); none yet: not known. `complete` false: some group was not read (untie_inputs.ts) -- the tree read with
   * what was, the untie not done on it */
  private waiting: { members: Members; start: string; quiet: ReadonlySet<string>; complete: boolean } | null = null;
  /** (S2) why the untie failed as the platform started this time; null: it did not. Not tried again before the next
   * start: the tree is read untied meanwhile (`read`), and changing it refused (`change`). */
  failed: string | null = null;
  /** the platform's log, said where the untie waits (`waits`): <home>/logs/platform.log, as main.ts gives it -- an
   * instance's galaxia.db is in its server's folder (the split, DESIGN.md step 42); none: beside galaxia.db, a whole
   * home's */
  log: string | null = null;

  constructor(store: Store, now: () => number) {
    this.store = store;
    this.now = now;
    store.declare({
      name: "nodes",
      owner: OWNER,
      statements: [SCHEMA[0], SCHEMA[1]],
      merged: (db, group, to) => this.merged(new Writer(db, this.nowIso()), group, to),
    });
    store.declare({
      name: "items",
      owner: OWNER,
      statements: [SCHEMA[2], SCHEMA[3]],
      onMove: (db, _group, to, actors) => this.moved(new Writer(db, this.nowIso()), to, actors),
      onDiscard: (db, _group, actor) => {
        const w = new Writer(db, this.nowIso());
        w.dropItem(actor);
        w.tidyTasks();
      },
    });
    store.declare({ name: "node_numbers", owner: OWNER, statements: [SCHEMA[4]] });
    store.declare({
      name: "groups",
      owner: OWNER,
      statements: [SCHEMA[5]],
      merged: (db, group) => void db.prepare("DELETE FROM groups WHERE name = ?").run(group), // (its title gone)
    });
    store.declare({ name: "untie_pending", owner: OWNER, statements: [SCHEMA[6]] });
    store.declare({
      name: "actor_placements",
      owner: OWNER,
      statements: [
        "CREATE TABLE IF NOT EXISTS actor_placements (actor TEXT PRIMARY KEY)",
        ...(["INSERT", "UPDATE", "DELETE"] as const).map((op) => {
          const row = op === "DELETE" ? "OLD" : "NEW";
          return `CREATE TRIGGER IF NOT EXISTS actor_placements_${op.toLowerCase()} AFTER ${op} ON items
            WHEN ${row}.item NOT LIKE 'app:%'
            BEGIN INSERT INTO actor_placements (actor) VALUES (${row}.item) ON CONFLICT (actor) DO NOTHING; END`;
        }),
      ],
    });
    store.migration(VERSION, OWNER, migrate);
    store.migration(GROUPS_VERSION, OWNER, withGroups);
    store.migration(UNTIE_VERSION, OWNER, toUntie);
  }

  nowIso(): string {
    return isoUtc(this.now());
  }

  /** The tree as it is kept now, read-only (empty while none is kept): tied still, where the untie is not done. */
  kept(): Snapshot {
    return this.store.reading((db) => snapshotOf(db));
  }

  /** The tree now, read-only (empty while none is kept): untied always -- one kept as before the untie read as it
   * will be after it (untie.ts), with the members and start group last known (`know`). */
  read(): Snapshot {
    const s = this.kept();
    return s.tied ? this.untied(s).tree : s;
  }

  /** `s`, kept as before the untie, as it will be after it. */
  private untied(s: Snapshot): Untied {
    const k = this.waiting;
    return untie(s, { members: k?.members ?? new Map(), start: k?.start ?? "", quiet: k?.quiet, at: this.nowIso() });
  }

  /** (S2) What the untie is done with, read now: each group's members, the home's start group, the groups the list
   * hides now for being quiet (untie.ts's `quiet`). */
  know(members: Members, start: string, quiet: ReadonlySet<string> = new Set(), complete = true): void {
    this.waiting = { members, start, quiet, complete };
  }

  /** (S2) Once the untie waits past the start's minute of tries -- the agent service not answering, or a group of it not
   * read -- what the home says of it (in_home.ts's `list_update`): why, and the log that says so. None: not waiting so
   * (within that minute the list reads as it will be, nothing said, a change asked "in a moment"). */
  waits(): { state: "waiting"; why: string; log: string } | null {
    if (this.failed === null || !this.tied()) return null;
    return {
      state: "waiting",
      why: this.failed,
      log: this.log ?? path.join(path.dirname(this.store.file), "logs", "platform.log"),
    };
  }

  /** Whether a change of the tree is refused now (`change` without `evenWaiting`): the untie to be done, and it can't be
   * yet -- the members not all known, or it failed as the platform started. */
  refuses(): boolean {
    return this.tied() && (!this.waiting?.complete || this.failed !== null);
  }

  /** Why the tree can't be changed now (`change`), the untie waiting. */
  private waitingWhy(): string {
    const w = this.waits();
    return w
      ? `moving and filing wait until your list is made plain folders, which can't be done yet: ${w.why} ` +
          `(the platform's log, ${w.log}, says why; it is tried again at the next start)`
      : "your list is being updated to plain folders: try again in a moment";
  }

  /** (S2) {group: the folder the untie made of it} -- done, or as it will be: what the page carries the reader's
   * folded folders over by, once (the home's `became`). Nothing else follows from it. */
  became(): Map<string, string> {
    const s = this.kept();
    if (s.tied) return this.untied(s).folders;
    return this.store.reading((db) => {
      const out = new Map<string, string>();
      if (db && has(db, "groups") && columns(db, "groups").includes("became"))
        for (const r of db.prepare("SELECT name, became FROM groups WHERE became IS NOT NULL").all() as {
          name: string;
          became: string;
        }[])
          out.set(r.name, r.became);
      return out;
    });
  }

  /** Whether what the untie is done with is known (`know`). */
  known(): boolean {
    return this.waiting !== null;
  }

  /** Whether the untie is still to be done. */
  tied(): boolean {
    return this.kept().tied;
  }

  /** (S2) The untie done (untie.ts), with what `know` was given: the file copied beside itself first (UNTIE_BACKUP,
   * as it is right before), then the tree, the groups' titles and the coordinator agents over a folder of groups
   * changed and the untie marked done, in one transaction -- all of it, or nothing -> what it did; null: done already.
   * Error: not done (the members not known yet; the file not copied; the transaction rolled back), the tree as it was. */
  untie(): Untied | null {
    if (!this.tied()) return null;
    if (!this.waiting?.complete) throw new Error("the groups' members are not all known yet");
    const file = this.store.file;
    if (file !== ":memory:") {
      const copy = file + UNTIE_BACKUP;
      fs.rmSync(copy, { force: true });
      this.store.reading((db) => db?.exec(`VACUUM INTO '${copy.replace(/'/g, "''")}'`));
    }
    const more = this.store.tables.has("coordinator_over") ? ["coordinator_over"] : [];
    return this.store.transaction(OWNER, [...TABLES, ...more], (db) => {
      const s = snapshotOf(db);
      if (!s.tied) return null; // (another platform's, meanwhile)
      const u = this.untied(s);
      db.exec("DELETE FROM items");
      db.exec("DELETE FROM nodes");
      const put = db.prepare(
        "INSERT INTO nodes (id, kind, parent, name, hidden, closed, at, changed, grp, pos) " +
          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
      );
      for (const n of u.tree.nodes.values())
        put.run(n.id, n.kind, n.parent, n.name, n.hidden, n.closed, n.at, n.changed, n.grp, n.pos ?? null);
      const item = db.prepare("INSERT INTO items (item, node, at) VALUES (?, ?, ?)");
      for (const i of u.tree.items.values()) item.run(i.item, i.node, i.at);
      const w = new Writer(db, this.nowIso());
      for (const [kind, n] of u.tree.numbers) if (kind === "folder" || kind === "task") w.counted(kind, n);
      const title = db.prepare("INSERT INTO groups (name, title) VALUES (?, ?) ON CONFLICT (name) DO NOTHING");
      for (const [g, named] of u.titles) title.run(g, named);
      const became = db.prepare(
        "INSERT INTO groups (name, title, became) VALUES (?, '', ?) ON CONFLICT (name) DO UPDATE SET became = excluded.became",
      );
      for (const [g, f] of u.folders) became.run(g, f);
      if (more.length)
        for (const r of db.prepare("SELECT agent, over FROM coordinator_over").all() as {
          agent: string;
          over: string;
        }[])
          if (overAfter(r.over) !== r.over)
            db.prepare("UPDATE coordinator_over SET over = ? WHERE agent = ?").run(overAfter(r.over), r.agent);
      pauseForRehearsal();
      db.exec("DELETE FROM untie_pending");
      return u;
    });
  }

  /** `fn` given a Writer in a transaction of its own, rolled back if it throws -> what it answers. The untie first,
   * where it is still to be done (`untie`); where it can't be now (the members not all known yet; it failed as the
   * platform started): FolderError, saying why, nothing changed -- but with `evenWaiting` (what keeps the user's work
   * going: an agent's own executor or an app's agent put in its task, tasks.ts), written as the tree is kept, tied
   * still, which the untie carries over as any. */
  change<T>(fn: (w: Writer) => T, more: readonly string[] = [], o: { evenWaiting?: boolean } = {}): T {
    if (this.tied()) {
      const waits = this.refuses();
      if (waits && !o.evenWaiting) throw new FolderError(this.waitingWhy());
      if (!waits) this.untie();
    }
    return this.store.transaction(OWNER, [...TABLES, ...more], (db) => fn(new Writer(db, this.nowIso())));
  }

  /** Actors `actors` (app windows among them, "app:<id>") moved to group `to` by the agent layer: each kept where it
   * is filed (S2: a group is no place in the list); a task with any of them goes whole -- its group `to` -- the others
   * in it leaving it for where the task is. */
  private moved(w: Writer, to: string, actors: readonly string[]): void {
    const moving = new Set(actors);
    const tasks = new Set<string>();
    for (const a of actors) {
      const row = w.item(a);
      if (row && kindOf(row.node) === "task") tasks.add(row.node);
    }
    for (const t of tasks) {
      const r = w.row(t);
      for (const other of w.itemsIn(t)) if (!moving.has(other)) w.leave(other, r?.parent ?? null);
      if (r && kindOf(r.parent) !== "group") w.put(t, { grp: to }); // (one tied still: the untie gives its group)
    }
    w.tidyTasks();
  }

  /** Group `group` merged into `to` by the agent layer: its tasks `to`'s, and each folder that starts what starts in
   * it in `group` (its group setting) starting it in `to` -- `group` is gone; nothing filed anywhere moves (S2). On a
   * tree tied still, as before the untie: its actors out of its folders, its tasks at the other group's top, its own
   * row gone -- what the untie makes of it then. */
  private merged(w: Writer, group: string, to: string): void {
    const s = w.snapshot();
    if (!s.tied) {
      for (const n of s.nodes.values())
        if ((n.kind === "task" || n.kind === "folder") && n.grp === group) w.put(n.id, { grp: to });
      w.tidyTasks();
      return;
    }
    for (const i of s.items.values())
      if (!isApp(i.item) && kindOf(i.node) !== "task" && s.groupOf(i.node) === group) w.dropItem(i.item);
    for (const n of s.nodes.values())
      if (n.kind === "task" && s.groupOf(n.id) === group) w.moveTask(n.id, groupNode(to));
    const own = groupNode(group);
    const r = w.row(own);
    if (r) {
      const inFolderOfGroups = kindOf(r.parent) === "folder" && s.groupOf(r.parent) === null;
      w.put(own, { parent: inFolderOfGroups ? null : r.parent, name: "", hidden: null, changed: null });
      w.prune(own);
    }
    w.tidyTasks();
  }
}

// lighthouse.db's steps for the list's tree (nodes.ts): version 2, the tables before carried into `nodes` and `items`;
// 3 (step 35), the nodes' group settings; 4 (S2 of step 35's untie), the groups' titles in their own table and the untie
// marked pending on a file from before.
import type { SqlDb } from "../../shared/store.ts";
import { columns, has, version } from "../../shared/store.ts";
import { isoUtc } from "../../shared/clock.ts";
import {
  ALL,
  folderNode,
  GROUP_NODE,
  groupNode,
  isApp,
  type ItemRow,
  type Kind,
  kindOf,
  markedNode,
  SCHEMA,
  taskNode,
  Writer,
} from "./nodes.ts";

type Old = Record<string, unknown>;

function rows(db: SqlDb, table: string, sql: string): Old[] {
  return has(db, table) ? (db.prepare(sql).all() as Old[]) : [];
}

function sequence(db: SqlDb, table: string): number {
  if (!has(db, "sqlite_sequence")) return 0;
  const r = db.prepare("SELECT seq FROM sqlite_sequence WHERE name = ?").get(table) as { seq: number } | undefined;
  return r ? Number(r.seq) : 0;
}

/** lighthouse.db's step to version 2: the tables the tree was kept in before (version 1's) carried into `nodes` and
 * `items`, once, in the store's transaction; they are left as they were, unread (an older platform still starts on
 * them). A folder of groups is numbered after the folders in groups (`groups:<n>` -> folder n + the highest of
 * theirs), and the coordinator agents and hidden marks naming one follow. */
export function migrate(db: SqlDb): void {
  for (const statement of SCHEMA) db.exec(statement);
  if ((db.prepare("SELECT count(*) AS n FROM nodes").get() as { n: number }).n) return; // carried over already
  const w = new Writer(db, isoUtc(Date.now() / 1000));
  const str = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

  // the folders in groups, their numbers kept
  const folders = rows(db, "folders", "SELECT id, group_name, parent, name, at, closed FROM folders ORDER BY id");
  const groupOfFolder = new Map(folders.map((f) => [Number(f.id), str(f.group_name)]));
  let folderTop = sequence(db, "folders");
  for (const f of folders) {
    const id = Number(f.id);
    folderTop = Math.max(folderTop, id);
    const parent = f.parent === null ? null : Number(f.parent);
    const up =
      parent !== null && groupOfFolder.get(parent) === str(f.group_name)
        ? folderNode(parent)
        : groupNode(str(f.group_name));
    w.put(folderNode(id), {
      kind: "folder",
      parent: up,
      name: str(f.name),
      closed: f.closed === null || f.closed === undefined ? null : str(f.closed),
      at: str(f.at) || w.at,
    });
  }
  // the folders of groups, numbered after them
  const ofGroups = rows(db, "gatherer_folders", "SELECT id, parent, name, at FROM gatherer_folders ORDER BY id");
  const renumbered = new Map(ofGroups.map((f) => [Number(f.id), folderTop + Number(f.id)]));
  for (const f of ofGroups)
    w.put(folderNode(renumbered.get(Number(f.id)) as number), {
      kind: "folder",
      parent:
        f.parent === null || !renumbered.has(Number(f.parent))
          ? null
          : folderNode(renumbered.get(Number(f.parent)) as number),
      name: str(f.name),
      at: str(f.at) || w.at,
    });
  w.counted("folder", folderTop + Math.max(sequence(db, "gatherer_folders"), ...ofGroups.map((f) => Number(f.id)), 0));
  for (const r of rows(db, "gatherers_filed", "SELECT group_name, folder, at FROM gatherers_filed ORDER BY at")) {
    const into = renumbered.get(Number(r.folder));
    if (into !== undefined) w.put(groupNode(str(r.group_name)), { parent: folderNode(into), at: str(r.at) || w.at });
  }
  // where each item is: actors filed in their group's folders; app windows and groups placed
  const inGroup = (group: string, folder: unknown): string =>
    folder !== null && folder !== undefined && groupOfFolder.get(Number(folder)) === group
      ? folderNode(Number(folder))
      : groupNode(group);
  for (const r of rows(db, "filed", "SELECT group_name, channel, folder, at FROM filed ORDER BY at, rowid")) {
    const node = inGroup(str(r.group_name), r.folder);
    if (kindOf(node) === "folder") {
      w.db
        .prepare("INSERT OR REPLACE INTO items (item, node, at) VALUES (?, ?, ?)")
        .run(str(r.channel), node, str(r.at));
    }
  }
  for (const r of rows(db, "placed", "SELECT item, group_name, folder, at FROM placed ORDER BY at, rowid")) {
    const item = str(r.item);
    const node = inGroup(str(r.group_name), r.folder);
    if (item.startsWith(GROUP_NODE)) w.put(item, { kind: "group", parent: node, at: str(r.at) || w.at });
    else w.db.prepare("INSERT OR REPLACE INTO items (item, node, at) VALUES (?, ?, ?)").run(item, node, str(r.at));
  }
  // the tasks, each where the first of its actors is (else its first window), its items in it
  const tasked = rows(db, "tasked", "SELECT group_name, channel, task, at FROM tasked ORDER BY at, rowid");
  let taskTop = sequence(db, "tasks");
  for (const t of rows(db, "tasks", "SELECT id, group_name, name, at FROM tasks ORDER BY id")) {
    const id = Number(t.id);
    taskTop = Math.max(taskTop, id);
    const members = tasked.filter((r) => Number(r.task) === id && str(r.group_name) === str(t.group_name));
    if (members.length < 2) continue;
    const first =
      members.find((m) => !isApp(str(m.channel)) && w.item(str(m.channel))) ??
      members.find((m) => isApp(str(m.channel)) && w.item(str(m.channel)));
    const place = first ? (w.item(str(first.channel)) as ItemRow).node : groupNode(str(t.group_name));
    w.put(taskNode(id), { kind: "task", parent: place, name: str(t.name), at: str(t.at) || w.at });
    for (const m of members)
      w.db
        .prepare("INSERT OR REPLACE INTO items (item, node, at) VALUES (?, ?, ?)")
        .run(str(m.channel), taskNode(id), str(m.at));
  }
  w.counted("task", taskTop);
  // the groups' titles, the hidden marks, when each group's list changed
  for (const r of rows(db, "titles", "SELECT group_name, title, at FROM titles"))
    w.put(groupNode(str(r.group_name)), { name: str(r.title) });
  for (const r of rows(db, "hiding", "SELECT group_name, choice FROM hiding")) {
    let key = str(r.group_name);
    const m = /^groups:(\d+)$/.exec(key);
    if (m && renumbered.has(Number(m[1]))) key = `groups:${renumbered.get(Number(m[1]))}`;
    const node = markedNode(key);
    if (kindOf(node) === "group" || node === ALL) w.put(node, { kind: kindOf(node) as Kind, hidden: str(r.choice) });
    else if (w.row(node)) w.put(node, { hidden: str(r.choice) });
  }
  for (const r of rows(db, "folders_changed", "SELECT group_name, at FROM folders_changed"))
    w.put(groupNode(str(r.group_name)), { changed: Number(r.at) });
  // the coordinator agents over a folder of groups (each row once: an old number may be another's new one)
  for (const r of rows(db, "coordinator_over", "SELECT agent, over FROM coordinator_over")) {
    const m = /^groups:(\d+)$/.exec(str(r.over));
    if (m && renumbered.has(Number(m[1])))
      db.prepare("UPDATE coordinator_over SET over = ? WHERE agent = ?").run(
        `groups:${renumbered.get(Number(m[1]))}`,
        str(r.agent),
      );
  }
}

/** (step 35) lighthouse.db's step to version 3: the nodes given their group settings (`grp`), every one unset -- a
 * folder's group its parent's, a group's its own, as before. Only a column added: nothing is moved, renamed or
 * renumbered, so the list reads as it did. Again on a file that has the column: nothing. */
export function withGroups(db: SqlDb): void {
  if (!has(db, "nodes")) return; // (made at the version, with the column: SCHEMA)
  if (!columns(db, "nodes").includes("grp")) db.exec("ALTER TABLE nodes ADD COLUMN grp TEXT");
}

/** (S2) lighthouse.db's step to version 4: the groups' titles in a table of their own (`groups`), from their nodes; on
 * a file from before (one of version 1 or more), the untie marked still to be done (`untie_pending`), for the
 * platform to do as it starts, once the agent service answers (Nodes's `untie`); the folders' kept places (`pos`) a
 * column, none set. A new file is made untied. Nothing else is moved: until the untie is done, the tree is read untied (Nodes's `read`). Again: nothing. */
export function toUntie(db: SqlDb): void {
  const old = version(db) >= 1;
  for (const statement of SCHEMA) db.exec(statement);
  if (!columns(db, "nodes").includes("pos")) db.exec("ALTER TABLE nodes ADD COLUMN pos INTEGER"); // (the folders' kept places)
  db.exec(
    "INSERT INTO groups (name, title) SELECT substr(id, 7), name FROM nodes " +
      "WHERE kind = 'group' AND name != '' AND id NOT LIKE 'group:self:%' ON CONFLICT (name) DO NOTHING",
  );
  if (old && db.prepare("SELECT 1 FROM untie_pending LIMIT 1").get() === undefined)
    db.prepare("INSERT INTO untie_pending (since) VALUES (?)").run(isoUtc(Date.now() / 1000));
}

// The LIST'S TREE as the home gives it (the platform's relationships/tree/nodes.ts, `listOf`): `nodes` -- every folder
// and task, and the list's top ("all") where it has a hidden mark, each with the node it is in (null: the top) -- and
// `items`, {item: the node it is under} (an actor by its channel, an app window as "app:<id>"; none: at the list's top).
// Groups are no part of it (step 35's untie): an item's group is the home's (its `gatherers`, `app_groups`), wherever it
// is filed; a folder's `group` is only what starts in it gets. And the views the list's helpers read it by
// (`listViews`), made once a home (kept by its `nodes` and `items`):
//
//     tree      the folders -- [{id, parent, name, closed, hidden, group?, pos?}], parent null at the top -- and what
//               is filed in them, {item: folder id}: a task's items filed where the task is, an item at the top in none
//     tasks     the tasks and what is in them: {tasks: [{id, name}], tasked: {item: id}}
//     hiding    the hidden marks, by node ("folder:<n>", "task:<n>", "all"): "hidden" | "shown"
//
// And the edits a page makes at once, as the platform will (`withTree`, `withMark`): the home's `nodes` and `items` made
// again, the views read from them after. Folders beside one another are in their PLACE (`byPlace`): those with a kept
// place (`pos`: the untie's, the group boxes' order as they were drawn) first, by it; then the others by name.
import type { Folder, Tasks } from "./types";

export type NodeKind = "folder" | "task" | "all";
export interface ListNode {
  id: string;
  kind: NodeKind;
  parent: string | null;
  name: string;
  hidden: string | null;
  closed: string | null;
  /** (step 35) a folder's own group setting, where it has one -- what starts in it gets: a group's name, or "self:" (on
   * its own); none, its parent's */
  group?: string;
  /** (step 35) a folder's kept place among the folders beside it (the untie's, for a group's box made a folder and the
   * folders beside it: the boxes' order as drawn) -- never changed after; none, by its name after those that have one */
  pos?: number;
}
/** A folder of the list's tree, as its views have it. */
export interface TreeFolder extends Folder {
  /** its hidden mark ("hidden" | "shown"); none, null */
  hidden?: string | null;
  /** its own group setting (ListNode's `group`) */
  group?: string;
  /** its kept place among the folders beside it (ListNode's `pos`) */
  pos?: number;
}
/** The list's folders, and where each item is filed. */
export interface ListTree {
  folders: TreeFolder[];
  filed: Record<string, number>;
}
export interface ListViews {
  tree: ListTree;
  tasks: Tasks;
  hiding: Record<string, string>;
}
/** What a home holds of the tree. `left` (DESIGN.md step 44): {task number: the items the platform took out of it as
 * tasks became an app's record of its own agents} -- what a screen tab holding that task shows in its place. */
export interface ListHome {
  launch_instances?: readonly { id: string; name: string; machine: string; up: boolean | null }[];
  /** this Lighthouse instance as its server lists it -- its alias and its machine (none: a whole home's own) */
  this_instance?: { id: string; name: string; machine: string } | null;
  nodes?: readonly ListNode[] | null;
  items?: Readonly<Record<string, string>> | null;
  left?: Readonly<Record<string, readonly string[]>> | null;
}

/** A name for a person, by name (case aside), then as written. */
export const byName = (x: string, y: string): number =>
  x.localeCompare(y, undefined, { sensitivity: "base" }) || (x < y ? -1 : x > y ? 1 : 0);
const placed = (pos: number | null | undefined): pos is number => typeof pos === "number" && Number.isFinite(pos);
const order = (x: string, y: string): number => (x < y ? -1 : x > y ? 1 : 0);
/** Folders beside one another in their place (module doc), as the platform orders them (its relationships/tree's
 * `folderOrder`): a kept place (`pos`) first, by it; then the rest by name whatever its case, then as written, then by
 * number. */
export function byPlace(
  x: { id?: number; name: string; pos?: number | null },
  y: { id?: number; name: string; pos?: number | null },
): number {
  const [px, py] = [placed(x.pos), placed(y.pos)];
  if (px !== py) return px ? -1 : 1;
  return (
    (px && py ? (x.pos as number) - (y.pos as number) : 0) ||
    order(x.name.toLowerCase(), y.name.toLowerCase()) ||
    order(x.name, y.name) ||
    (x.id ?? 0) - (y.id ?? 0)
  );
}
/** Each folder's place in the list read from its top, a folder before those in it, each level by `byPlace`: {id: its
 * index}. A folder in one not there is at the top. */
export function folderOrder(tree: ListTree): Map<number, number> {
  const there = new Set(tree.folders.map((f) => f.id));
  const kids = new Map<number | null, TreeFolder[]>();
  for (const f of tree.folders) {
    const at = f.parent !== null && f.parent !== undefined && there.has(f.parent) ? f.parent : null;
    kids.set(at, [...(kids.get(at) ?? []), f]);
  }
  const out = new Map<number, number>();
  const walk = (id: number | null) => {
    for (const f of [...(kids.get(id) ?? [])].sort(byPlace))
      if (!out.has(f.id)) {
        out.set(f.id, out.size);
        walk(f.id);
      }
  };
  walk(null);
  return out;
}

const NONE: readonly ListNode[] = [];
const NO_ITEMS: Readonly<Record<string, string>> = {};

/** A folder's or task's number; null for another node. */
export function numberOf(id: string | null | undefined): number | null {
  const m = /^(?:folder|task):(\d+)$/.exec(id ?? "");
  return m ? Number(m[1]) : null;
}
export const folderNode = (n: number): string => `folder:${n}`;
/** A folder's node, or the list's top ("all") for none. */
export const nodeOf = (id: number | null | undefined): string =>
  id === null || id === undefined ? "all" : folderNode(id);

/** The views of `home`'s tree (module doc). */
export function viewsOf(nodes: readonly ListNode[], items: Readonly<Record<string, string>>): ListViews {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const folderAt = (id: string | null) => (id && id.startsWith("folder:") && byId.has(id) ? numberOf(id) : null);
  const v: ListViews = { tree: { folders: [], filed: {} }, tasks: { tasks: [], tasked: {} }, hiding: {} };
  for (const n of nodes) {
    if (n.kind === "folder")
      v.tree.folders.push({
        id: numberOf(n.id) as number,
        parent: folderAt(n.parent),
        name: n.name,
        closed: n.closed,
        hidden: n.hidden,
        ...(n.group ? { group: n.group } : {}),
        ...(placed(n.pos) ? { pos: n.pos } : {}),
      });
    else if (n.kind === "task") v.tasks.tasks.push({ id: numberOf(n.id) as number, name: n.name });
    if (n.hidden) v.hiding[n.id] = n.hidden;
  }
  v.tasks.tasks.sort((a, b) => a.id - b.id);
  for (const [item, node] of Object.entries(items)) {
    let at: string | null = node;
    if (node.startsWith("task:") && byId.has(node)) {
      v.tasks.tasked[item] = numberOf(node) as number;
      at = byId.get(node)?.parent ?? null;
    }
    const folder = folderAt(at);
    if (folder !== null) v.tree.filed[item] = folder;
  }
  return v;
}

const made = new WeakMap<object, WeakMap<object, ListViews>>();

/** The views of `home`'s tree, made once for its `nodes` and `items` as they are (module doc). */
export function listViews(home: ListHome): ListViews {
  const nodes = home.nodes ?? NONE;
  const items = home.items ?? NO_ITEMS;
  let byItems = made.get(nodes);
  if (!byItems) made.set(nodes, (byItems = new WeakMap()));
  let got = byItems.get(items);
  if (!got) byItems.set(items, (got = viewsOf(nodes, items)));
  return got;
}

// ---- the page's own edits, made at once, as the platform will (its answer, or the next home, has the last word)

/** `home`'s tree with its folders and what is filed in them as `change` leaves a copy of them: new `nodes` and `items`,
 * the rest as it was -- an item in a task takes its task where it is filed anew; one filed nowhere, at the top. */
export function withTree(
  home: ListHome,
  change: (tree: ListTree) => void,
): { nodes: ListNode[]; items: Record<string, string> } {
  const was = listViews(home).tree;
  const tree = structuredClone(was) as ListTree;
  change(tree);
  const had = new Map((home.nodes ?? NONE).filter((n) => n.kind === "folder").map((n) => [n.id, n]));
  const out: ListNode[] = (home.nodes ?? NONE).filter((n) => n.kind !== "folder");
  for (const f of tree.folders) {
    const id = folderNode(f.id);
    const kept = had.get(id);
    out.push({
      id,
      kind: "folder",
      parent: f.parent === null || f.parent === undefined ? null : folderNode(f.parent),
      name: f.name,
      hidden: f.hidden ?? kept?.hidden ?? null,
      closed: f.closed ?? null,
      ...(f.group ? { group: f.group } : {}),
      ...(placed(f.pos ?? kept?.pos) ? { pos: f.pos ?? kept?.pos } : {}),
    });
  }
  const items: Record<string, string> = { ...(home.items ?? NO_ITEMS) };
  for (const [item, node] of Object.entries(items)) {
    const task = node.startsWith("task:") ? out.findIndex((n) => n.id === node) : -1;
    const want = item in tree.filed ? folderNode(tree.filed[item]) : null;
    if (task >= 0) {
      // a task goes where one of its items was filed anew (its others, unchanged, go with it)
      if (tree.filed[item] !== was.filed[item]) out[task] = { ...out[task], parent: want };
    } else if (want !== null) items[item] = want;
    else delete items[item];
  }
  for (const [item, f] of Object.entries(tree.filed)) if (!(item in items)) items[item] = folderNode(f);
  return { nodes: out, items };
}

/** `home`'s tree with node `id`'s hidden mark (a folder's, a task's, "all") made `choice` ("": none). */
export function withMark(home: ListHome, id: string, choice: string): { nodes: ListNode[] } {
  const nodes = [...(home.nodes ?? NONE)];
  const at = nodes.findIndex((n) => n.id === id);
  const hidden = choice || null;
  if (at >= 0) nodes[at] = { ...nodes[at], hidden };
  else if (hidden && id === "all") nodes.push({ id, kind: "all", parent: null, name: "", hidden, closed: null });
  return { nodes };
}

/** The tree (`nodes`, `items`) whose views are `v` -- any of them given -- the views' other way (`viewsOf`): for a page
 * or test that has the list as views. A task sits where its first item is filed, else at the top. */
export function listFrom(v: Partial<ListViews>): { nodes: ListNode[]; items: Record<string, string> } {
  const nodes: ListNode[] = [];
  const items: Record<string, string> = {};
  const tree = v.tree ?? { folders: [], filed: {} };
  const there = new Set(tree.folders.map((f) => f.id));
  for (const f of tree.folders)
    nodes.push({
      id: folderNode(f.id),
      kind: "folder",
      // (a parent not there: at the top, as the views read it)
      parent: f.parent === null || f.parent === undefined || !there.has(f.parent) ? null : folderNode(f.parent),
      name: f.name,
      hidden: f.hidden ?? null,
      closed: f.closed ?? null,
      ...(f.group ? { group: f.group } : {}),
      ...(placed(f.pos) ? { pos: f.pos } : {}),
    });
  for (const [item, f] of Object.entries(tree.filed)) items[item] = folderNode(f);
  const ts = v.tasks ?? { tasks: [], tasked: {} };
  for (const t of ts.tasks) {
    const members = Object.entries(ts.tasked)
      .filter(([, id]) => id === t.id)
      .map(([item]) => item);
    const first = members.find((m) => m in items);
    nodes.push({
      id: `task:${t.id}`,
      kind: "task",
      parent: first ? items[first] : null,
      name: t.name ?? "",
      hidden: null,
      closed: null,
    });
    for (const m of members) items[m] = `task:${t.id}`;
  }
  for (const [key, choice] of Object.entries(v.hiding ?? {})) {
    const at = nodes.find((n) => n.id === key);
    if (at) at.hidden = choice;
    else if (key === "all")
      nodes.push({ id: "all", kind: "all", parent: null, name: "", hidden: choice, closed: null });
  }
  return { nodes, items };
}

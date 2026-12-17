// The list's tree as the home gives it (the home read's `nodes` and `items`, tree.list's answer): nodes.ts's tree, its
// folders in the list's order (`folderOrder`: their kept places first, then by name), each item's node.
import { type Kind, type NodeRow, numberOf, type Snapshot } from "./nodes.ts";

/** A node as the home gives it (`listOf`). */
export type ListNode = {
  id: string;
  kind: Kind;
  parent: string | null;
  name: string;
  hidden: string | null;
  closed: string | null;
  /** (step 35) its own group setting, where it has one: a group's name, or ALONE ("self:"); none: unset (its parent's;
   * a group's, its own) */
  group?: string;
  /** (S2) a folder's kept place among the folders beside it (`folderOrder`); none: by name, after those with one */
  pos?: number;
};
/** The list's tree as the home gives it: `nodes` -- every folder (in a group, or of groups: none above it), task, and
 * group or the top ("all") with a place, title or hidden mark; by kind, folders in their order (`folderOrder`), tasks by
 * number -- and `items`, {item: the node it is under} (an item with none: at its group's top), in the order put there. */
/** `left` (DESIGN.md step 44; relationships/tasks.ts's): {task number: the items taken out of it}. */
export type ListTree = { nodes: ListNode[]; items: Record<string, string>; left?: Record<string, string[]> };

const KIND_ORDER: Record<Kind, number> = { all: 0, group: 1, folder: 2, task: 3 };

/** (S2) The order of folders beside each other, the page's too: those with a kept place (`pos`) first, by it; then
 * those with none, by name, whatever its case, then as written, then by number. */
export function folderOrder(a: Pick<NodeRow, "id" | "name" | "pos">, b: Pick<NodeRow, "id" | "name" | "pos">): number {
  const pa = a.pos ?? null,
    pb = b.pos ?? null;
  if (pa !== null || pb !== null) {
    if (pa === null) return 1;
    if (pb === null) return -1;
    if (pa !== pb) return pa - pb;
  }
  const la = a.name.toLowerCase(),
    lb = b.name.toLowerCase();
  return (
    (la < lb ? -1 : la > lb ? 1 : 0) ||
    (a.name < b.name ? -1 : a.name > b.name ? 1 : 0) ||
    (numberOf(a.id) ?? 0) - (numberOf(b.id) ?? 0)
  );
}

/** The list's tree as the home gives it (ListTree), from `s`. */
export function listOf(s: Snapshot): ListTree {
  const shown = [...s.nodes.values()].filter(
    (n) =>
      (n.kind !== "group" && n.kind !== "all") ||
      n.parent !== null ||
      n.name !== "" ||
      n.hidden !== null ||
      n.grp !== null,
  );
  shown.sort(
    (a, b) =>
      KIND_ORDER[a.kind] - KIND_ORDER[b.kind] ||
      (a.kind === "folder" ? folderOrder(a, b) : 0) ||
      (numberOf(a.id) ?? 0) - (numberOf(b.id) ?? 0) ||
      (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
  );
  const nodes = shown.map((n) => ({
    id: n.id,
    kind: n.kind,
    parent: n.parent,
    name: n.name,
    hidden: n.hidden,
    closed: n.closed,
    ...(n.grp !== null ? { group: n.grp } : {}),
    ...(n.kind === "folder" && n.pos != null ? { pos: n.pos } : {}),
  }));
  const items: Record<string, string> = {};
  for (const i of s.items.values()) items[i.item] = i.node;
  return { nodes, items };
}

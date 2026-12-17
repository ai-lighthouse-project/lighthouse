// THE UNTIE (DESIGN.md, step 35, S2): the list's tree as it was kept before it -- each group a node, "group:<name>",
// drawn as its box, the folders and tasks under it its own, an actor or app window with no row at its group's top --
// made the tree after it: folders, tasks and items alone, no node or item naming a group. A group is then only who
// shares context with whom (the agent layer's), never a place in the list. Done once, as the platform starts and the
// agent service answers (relationships.ts's `untie`, nodes.ts's `Nodes.untie`: in one transaction, the file copied
// first); until it is done, every read sees the tree as it will be (nodes.ts's `Nodes.read`), so neither the page nor
// a coordinator agent's scope ever sees a mixed shape.
//
// The tree it makes from `s`, the members of each group (`members`: the agent layer's actors, the platform's app
// windows) and the home's start group (`start`, the list's top's, drawn there since step 35's 2b):
//
//   each group of the home but the start group, and each group with a node (actors on their own aside), a FOLDER in
//       its place: named by its title, else its name; in the folder its node was in (a group's: that group's folder;
//       the start group's: the top); its hidden mark kept -- one with none that the list hides now, as a group quiet
//       for a week was (`quiet`), "hidden" -- its group setting that group, or the one its node had (what starts in it
//       gets it); made when its node was. Numbered after every folder there was, by the groups' names.
//   the folders beside one made of a group's box (it too) each given a KEPT PLACE (`pos`), in the order the list drew
//       them: a group's own folders by name, the groups placed in its box by title, the folders of groups by name, the
//       groups at the top or in a folder of groups in the home's order (`members`' order) -- so the list keeps the
//       boxes' order; a folder made after has none, and goes after them, by name (nodes.ts's `folderOrder`)
//   what was in a group's node -- its folders, its tasks, groups placed there, items -- is in that folder; what was in
//       the start group's, at the top
//   each actor and app window of a group with no row (at its group's top) given one in its folder; the start group's
//       left with none (at the top, where they are drawn)
//   an actor on its own ("group:self:<channel>") filed where its node was (the top: no row), its node gone, what was
//       in it where it was
//   a task's group (`grp`, the group of its items) the group it was under
//   an item's row naming a node that is not there: none (it is where its group's members go)
//
// The groups' titles go to the `groups` table (titles.ts) with the conversion; a coordinator agent over a folder of
// groups ("groups:<n>") is over that folder ("folder:<n>"), one over a group over its actors wherever they are.
import { compare } from "../../shared/order.ts";
import { ALL, folderNode, groupNamed, kindOf, numberOf, type ItemRow, type NodeRow, Snapshot } from "./nodes.ts";

/** An actor's or app window's keys as items name it: an actor's channel, then the one it was started under; an app
 * window's "app:<instance id>". */
export type Member = readonly string[];
/** {group: its actors and app windows} -- every group of the home, the empty ones too. */
export type Members = ReadonlyMap<string, readonly Member[]>;

export const ALONE = "self:";

/** Whether `s` is kept as before the untie: a node or item names a group. */
export function tied(s: Snapshot): boolean {
  for (const n of s.nodes.values()) if (n.kind === "group" || kindOf(n.parent) === "group") return true;
  for (const i of s.items.values()) if (kindOf(i.node) === "group") return true;
  return false;
}

export type Untied = {
  /** the tree after it */
  tree: Snapshot;
  /** {group: the folder made of it} */
  folders: Map<string, string>;
  /** {group: its title} of each group with one */
  titles: Map<string, string>;
};

/** The tree `s` untied (module doc); `at` when what is made now is made. A tree not tied: as it is. */
export function untie(
  s: Snapshot,
  o: { members: Members; start: string; at: string; quiet?: ReadonlySet<string> },
): Untied {
  const out = new Snapshot();
  for (const [k, v] of s.numbers) out.numbers.set(k, v);
  const folders = new Map<string, string>();
  const titles = new Map<string, string>();
  const groupRows = new Map<string, NodeRow>();
  for (const n of s.nodes.values()) if (n.kind === "group") groupRows.set(groupNamed(n.id) as string, n);
  // every group named: the home's, those with a node, those a node or item names
  const named = new Set<string>([...o.members.keys(), ...groupRows.keys()]);
  for (const n of s.nodes.values()) if (kindOf(n.parent) === "group") named.add(groupNamed(n.parent) as string);
  for (const i of s.items.values()) if (kindOf(i.node) === "group") named.add(groupNamed(i.node) as string);
  for (const [g, r] of groupRows) if (r.name && !g.startsWith(ALONE)) titles.set(g, r.name);
  for (const [g, title] of s.titles) if (title) titles.set(g, title); // (the `groups` table's: the later word)

  // a folder for each group but the start group and those on their own, numbered by name
  let last = s.last("folder");
  for (const g of [...named].sort(compare))
    if (g && g !== o.start && !g.startsWith(ALONE)) folders.set(g, folderNode(++last));
  if (folders.size) out.numbers.set("folder", Math.max(out.numbers.get("folder") ?? 0, last));

  /** Where what was in node `id` is now: a group's, its folder (the start group's, one on its own's: where its node
   * was); a folder's or task's, itself; none, the top. */
  const placeOf = (id: string | null, seen = new Set<string>()): string | null => {
    if (id === null || id === ALL) return null;
    const g = groupNamed(id);
    if (g === null) return id;
    if (folders.has(g)) return folders.get(g) as string;
    if (seen.has(id)) return null;
    seen.add(id);
    return placeOf(groupRows.get(g)?.parent ?? null, seen);
  };
  /** The nearest group at or above node `id` in `s` (a task's). */
  const groupAbove = (id: string): string | null => {
    const seen = new Set<string>();
    for (let at: string | null = id; at && !seen.has(at); at = s.nodes.get(at)?.parent ?? null) {
      seen.add(at);
      const g = groupNamed(at);
      if (g !== null) return g;
    }
    return null;
  };

  for (const n of s.nodes.values()) {
    if (n.kind === "group") continue;
    const row: NodeRow = { ...n, parent: placeOf(n.parent) };
    if (n.kind === "task" && row.grp === null) row.grp = groupAbove(n.id);
    out.nodes.set(n.id, row);
  }
  for (const [g, f] of folders) {
    const r = groupRows.get(g);
    out.nodes.set(f, {
      id: f,
      kind: "folder",
      parent: placeOf(r?.parent ?? null),
      name: titles.get(g) || g,
      hidden: r?.hidden ?? (o.quiet?.has(g) ? "hidden" : null),
      closed: null,
      at: r?.at || o.at,
      changed: null,
      grp: r?.grp || g,
    });
  }
  keepPlaces(s, out, folders, [...o.members.keys()], groupRows, groupAbove);
  const there = (node: string): boolean => out.nodes.has(node);
  const rows: ItemRow[] = [];
  for (const i of s.items.values()) {
    const node = kindOf(i.node) === "group" ? placeOf(i.node) : i.node;
    if (node !== null && there(node)) rows.push({ ...i, node });
  }
  const has = new Set(rows.map((r) => r.item));
  // an actor on its own filed where its node was
  for (const [g, r] of groupRows) {
    if (!g.startsWith(ALONE)) continue;
    const channel = g.slice(ALONE.length);
    const at = placeOf(r.parent);
    if (channel && at !== null && there(at) && !has.has(channel)) {
      rows.push({ item: channel, node: at, at: r.at || o.at });
      has.add(channel);
    }
  }
  // each member of a group with a folder, with no row: in it
  for (const g of [...o.members.keys()].sort(compare)) {
    const f = folders.get(g);
    if (f === undefined) continue;
    for (const keys of o.members.get(g) ?? []) {
      if (!keys.length || keys.some((k) => has.has(k))) continue;
      rows.push({ item: keys[0], node: f, at: o.at });
      has.add(keys[0]);
    }
  }
  for (const r of rows) out.items.set(r.item, r);
  return { tree: out, folders, titles };
}

/** The kept places (`pos`, module doc) of the folders of `out` beside each folder made of a group's box (`folders`),
 * as the list drew them before: by tier -- 0, a group's own folder; 1, a group placed in a group's box (by title);
 * 2, a folder of groups; 3, a group at the top or in a folder of groups (the home's order, `order`) -- then by name.
 * Numbered on from 1 across the tree, so a folder moved later keeps its place before those made after. */
function keepPlaces(
  s: Snapshot,
  out: Snapshot,
  folders: ReadonlyMap<string, string>,
  order: readonly string[],
  groupRows: ReadonlyMap<string, NodeRow>,
  groupAbove: (id: string) => string | null,
): void {
  const madeOf = new Map<string, string>();
  for (const [g, f] of folders) madeOf.set(f, g);
  const homeOrder = new Map<string, number>(order.map((g, i) => [g, i]));
  const inGroup = (id: string | null): boolean => id !== null && groupAbove(id) !== null;
  const tierOf = (n: NodeRow): [number, number, string] => {
    const g = madeOf.get(n.id);
    if (g === undefined) return [inGroup(s.nodes.get(n.id)?.parent ?? null) ? 0 : 2, 0, n.name.toLowerCase()];
    return inGroup(groupRows.get(g)?.parent ?? null)
      ? [1, 0, n.name.toLowerCase()]
      : [3, homeOrder.get(g) ?? order.length, g];
  };
  const parents = new Set<string>();
  for (const f of folders.values()) parents.add(out.nodes.get(f)?.parent ?? "");
  let pos = 0;
  for (const p of [...parents].sort(compare)) {
    const here = [...out.nodes.values()].filter((n) => n.kind === "folder" && (n.parent ?? "") === p);
    const keyed = here.map((n) => ({ n, k: tierOf(n) }));
    keyed.sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || compare(a.k[2], b.k[2]) || compare(a.n.id, b.n.id));
    for (const { n } of keyed) n.pos = ++pos;
  }
}

/** A coordinator agent's node after the untie: a folder of groups' ("groups:<n>") that folder's; any other as it is. */
export function overAfter(node: string): string {
  const m = /^groups:(\d+)$/.exec(node);
  return m ? folderNode(Number(m[1])) : node;
}

/** The numbers of the folders made of groups (for a log line): "making_ag -> folder 28, ...". */
export function said(u: Untied): string {
  return [...u.folders].map(([g, f]) => `${g} -> folder ${numberOf(f)}`).join(", ");
}

/** For the untie's rehearsal only: LIGHTHOUSE_UNTIE_PAUSE (milliseconds) held inside its transaction, so the platform
 * can be stopped there and the file shown as it was. */
export function pauseForRehearsal(): void {
  const ms = Number(process.env.LIGHTHOUSE_UNTIE_PAUSE || 0);
  if (ms > 0) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

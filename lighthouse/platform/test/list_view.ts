// The list's folders as the relationships/ tests read and make them (S2 of step 35's untie: one tree, a folder by its
// number, an item filed in one folder or at the top), on relationships_home.ts's fixture.
import { filedIn, pathOf } from "../src/relationships/tree/filing.ts";
import { folderNode, numberOf } from "../src/relationships/tree/nodes.ts";
import type { Relationships } from "../src/relationships/relationships.ts";

type Has = { places: Relationships };

/** {folders: [{id, parent, name, closed}] (by name, whatever its case), filed: {item: its folder's number}}: the whole
 * tree's (a task's items where their task is). */
export function view(p: Has): {
  folders: { id: number; parent: number | null; name: string; closed: string | null }[];
  filed: Record<string, number>;
} {
  const s = p.places.filing.read();
  const folders = [...s.nodes.values()]
    .filter((n) => n.kind === "folder")
    .map((n) => ({ id: numberOf(n.id) as number, parent: numberOf(n.parent), name: n.name, closed: n.closed }))
    .sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id - b.id);
  const filed: Record<string, number> = {};
  for (const i of s.items.values()) {
    const f = filedIn(s, i.item);
    if (f !== null) filed[i.item] = numberOf(f) as number;
  }
  return { folders, filed };
}

/** A folder made, in folder `parent` (none: the top) -> its number. */
export const mk = (p: Has, name: string, parent: number | null = null): number =>
  p.places.filing.folders.make(name, parent === null ? null : folderNode(parent));

/** Items filed in folder `fid` (none: the top). */
export const fileIn = (p: Has, items: string[], fid: number | null): void =>
  p.places.filing.file(items, fid === null ? null : folderNode(fid));

/** Folder `fid`'s path from the top; null for none. */
export const pathTo = (p: Has, fid: number | null): string | null =>
  fid === null ? null : pathOf(p.places.filing.read(), folderNode(fid)) || null;

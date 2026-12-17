// (Step 35) WHAT THIS BROWSER KEPT OF THE LIST BY GROUP, carried over to the one tree (carry-over.ts does it, once):
// a folder's open mark kept by its group and id, now by its id; a group's box open (not folded, as each was to begin
// with) -- now the folder it became (the home's `became`: what the untie made of its box, read for this alone) -- open;
// a folder of groups -- one holding a group's box -- open (as each was to begin with) unless folded; a box's saved and closed lines shown, by the
// folder's key, the start group's top's (and the actors on their own's) by the list's top's; the rail's busy folders
// folded by id, and where it was drilled in, a group's top as the folder it became.
import type { ListNode } from "@lighthouse/ui/home/list";
import { boxKey, folderKey } from "./rows";

/** What the list kept in this browser before (by group), and keeps now (by id). */
export interface Kept {
  foldersOpen: string[];
  folds: { Closed: string[]; Saved: string[] };
  busyFolded: string[];
  railAt: { g?: string; f?: number | null } | null;
}
/** What it kept before besides: the group boxes folded, the folders of groups folded. */
export interface KeptBefore extends Kept {
  collapsed: string[];
  gfFolded: number[];
}
/** What carrying over reads of the home: each group's `became`, the folders. */
export interface CarryHome {
  gatherers: { name: string; became?: string }[];
  nodes?: readonly ListNode[] | null;
}

const SEP = "\u0000";
/** The number of a folder's node ("folder:<n>"); null for another. */
const numberOf = (node: string | null | undefined): number | null => {
  const m = /^folder:(\d+)$/.exec(node || "");
  return m ? Number(m[1]) : null;
};
const afterSep = (k: string): string => (k.includes(SEP) ? k.slice(k.indexOf(SEP) + 1) : k);

/** What `was` kept, by id now. */
export function carried(home: CarryHome, was: KeptBefore): Kept {
  const became = new Map<string, number>();
  for (const g of home.gatherers) {
    const n = numberOf(g.became);
    if (n !== null) became.set(g.name, n);
  }
  const parentOf = new Map(
    (home.nodes ?? []).filter((n) => n.kind === "folder").map((n) => [numberOf(n.id)!, numberOf(n.parent)]),
  );
  const boxes = new Set(became.values());
  // a folder in a group's box, or that box: one of a group's then; any other, a folder of groups
  const inBox = (id: number): boolean => {
    for (let at: number | null = id, n = 0; at !== null && n < 500; at = parentOf.get(at) ?? null, n++)
      if (boxes.has(at)) return true;
    return false;
  };
  const open = new Set(was.foldersOpen.map(afterSep));
  const collapsed = new Set(was.collapsed);
  for (const [g, n] of became) if (!collapsed.has(g)) open.add(folderKey(n));
  // a folder of groups (one a group's box was in: above a box) open, as each was to begin with, unless folded
  const folded = new Set(was.gfFolded);
  for (const box of boxes)
    for (let at = parentOf.get(box) ?? null, n = 0; at !== null && n < 500; at = parentOf.get(at) ?? null, n++)
      if (!inBox(at) && !folded.has(at)) open.add(folderKey(at));
  const fold = (keys: string[]) => {
    const now = new Set<string>();
    for (const k of keys) {
      const f = k.includes(SEP) ? /^f(\d+)$/.exec(afterSep(k)) : null;
      if (f) now.add(boxKey(Number(f[1])));
      else if (/^f\d+$/.test(k) || k === boxKey(null)) now.add(k);
      else if (became.has(k)) now.add(boxKey(became.get(k)!));
      else now.add(boxKey(null)); // the start group's top, the actors on their own's: the list's top
    }
    return [...now];
  };
  const at = was.railAt;
  const f = at && typeof at.g === "string" ? (at.f ?? became.get(at.g) ?? null) : (at?.f ?? null);
  return {
    foldersOpen: [...open],
    folds: { Closed: fold(was.folds.Closed), Saved: fold(was.folds.Saved) },
    busyFolded: [...new Set(was.busyFolded.map(afterSep))],
    railAt: f === null ? null : { f },
  };
}

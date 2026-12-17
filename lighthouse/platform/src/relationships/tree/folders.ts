// THE LIST'S FOLDERS BY THEIR NODES (S1c, S2 of step 35's untie): one tree -- a folder's place is its parent node,
// another folder, or none (the list's top) -- each change made on the nodes in one transaction (storage.ts's
// `change`). A folder is no group's: what is in it keeps its own group, and its group setting (`grp`) only says what
// starts in it gets. A folder's name is unique among the folders beside it, whatever its case, and never holds "/".
//
//     make(name, parent)    a new folder in `parent` (null: the top), the folders it is in open again -> its number
//     rename(node, name)    its name
//     move(node, to)        it, and all in it, put in `to` (null: the top), `to` open again; never in itself
//     delete(node)          it gone, what was in it -- folders (" 2" after a name taken there), tasks, what is filed in
//                           it -- moved up into its parent
//     mark(node, closed)    it and every folder in it marked closed now, or open -> their numbers
//     opened(w, node)       a folder something is put in open again, and the folders it is in
import { cut, oneLine, textOf } from "../../shared/text.ts";
import { FolderError } from "../errors.ts";
import { folderNode, kindOf, numberOf, type Writer } from "./nodes.ts";
import { type Kept, place } from "./storage.ts";

export const FOLDER_CHARS = 60; // the longest name a folder takes

/** A folder's name as given, its spaces made one and its ends trimmed; FolderError for none, or one with "/". */
export function folderName(text: unknown): string {
  const name = cut(oneLine(textOf(text)), FOLDER_CHARS).trim();
  if (!name) throw new FolderError("a folder needs a name");
  if (name.includes("/")) throw new FolderError(`"${name}": folder names can't contain "/"`);
  return name;
}

const byNumber = (a: { id: string }, b: { id: string }) => (numberOf(a.id) as number) - (numberOf(b.id) as number);

/** Folder `node`, something put in it, open -- and the folders it is in. */
export function opened(w: Writer, node: string | null): void {
  const seen = new Set<string>();
  let at: string | null = node;
  while (at !== null && kindOf(at) === "folder" && !seen.has(at)) {
    seen.add(at);
    const r = w.row(at);
    if (!r) break;
    if (r.closed !== null) w.put(at, { closed: null });
    at = r.parent;
  }
}

export class Folders {
  private kept: Kept;
  constructor(kept: Kept) {
    this.kept = kept;
  }

  /** The name of a folder in `parent` (null: the top) named `name`, whatever its case, but `but`. */
  private beside(w: Writer, parent: string | null, name: string, but: string | null = null): string | null {
    const low = name.toLowerCase();
    for (const n of w.snapshot().inside(parent))
      if (n.kind === "folder" && n.id !== but && n.name.toLowerCase() === low) return n.name;
    return null;
  }

  private free(w: Writer, parent: string | null, name: string, but: string | null = null): void {
    const other = this.beside(w, parent, name, but);
    if (other !== null) throw new FolderError(`a folder named "${other}" is already there`);
  }

  /** Folder `node`'s row; FolderError for none. */
  private row(w: Writer, node: string) {
    const r = w.row(node);
    if (!r || r.kind !== "folder") throw new FolderError(`no folder ${numberOf(node) ?? node}`);
    return r;
  }

  /** Node `to` as a folder may be put in: none (the top) or a folder there. */
  private into(w: Writer, to: string | null): string | null {
    if (to === null || to === "all") return null;
    if (kindOf(to) === "task") throw new FolderError("a task holds no folders");
    return this.row(w, to).id;
  }

  make(name: unknown, parent: string | null): number {
    const named = folderName(name);
    return this.kept.change((w) => {
      const at = this.into(w, parent);
      opened(w, at);
      this.free(w, at, named);
      const n = w.next("folder");
      w.put(folderNode(n), { kind: "folder", parent: at, name: named, at: w.at, closed: null });
      return n;
    });
  }

  rename(node: string, to: unknown): void {
    const named = folderName(to);
    this.kept.change((w) => {
      const r = this.row(w, node);
      this.free(w, r.parent, named, node);
      if (named !== r.name) w.put(node, { name: named });
    });
  }

  move(node: string, to: string | null): void {
    this.kept.change((w) => {
      const r = this.row(w, node);
      const at = this.into(w, to);
      const seen = new Set<string>();
      for (let up: string | null = at; up !== null && !seen.has(up); up = w.row(up)?.parent ?? null) {
        seen.add(up);
        if (up === node) throw new FolderError(`"${r.name}" can't go in itself or in one of its own folders`);
      }
      this.free(w, at, r.name, node);
      if (r.parent !== at) w.put(node, { parent: at });
      opened(w, at);
    });
  }

  delete(node: string): void {
    this.kept.change((w) => {
      const r = this.row(w, node);
      const parent = r.parent;
      const inside = w.snapshot().inside(node);
      for (const c of inside.filter((k) => k.kind === "folder").sort(byNumber)) {
        let name = c.name;
        let n = 1;
        while (this.beside(w, parent, name, c.id) !== null) {
          n += 1;
          name = `${c.name} ${n}`;
        }
        w.put(c.id, { parent, name });
      }
      // what is filed in it (a task's items where their task is), by item: each moved up
      const s = w.snapshot();
      const tasks = new Set(inside.filter((k) => k.kind === "task").map((k) => k.id));
      const filed = [...s.items.values()]
        .filter((i) => i.node === node || tasks.has(i.node))
        .map((i) => i.item)
        .sort();
      for (const item of filed) place(w, item, parent);
      w.drop(node);
    });
  }

  mark(node: string, closed: boolean): number[] {
    return this.kept.change((w) => {
      this.row(w, node);
      const s = w.snapshot();
      const out: string[] = [];
      const todo = [node];
      while (todo.length) {
        // every folder in it, at any depth
        const f = todo.pop() as string;
        if (out.includes(f)) continue;
        out.push(f);
        for (const k of s
          .inside(f)
          .filter((x) => x.kind === "folder")
          .sort(byNumber))
          todo.push(k.id);
      }
      const at = closed ? this.kept.nowIso() : null;
      for (const f of out) if ((w.row(f)?.closed ?? null) !== at) w.put(f, { closed: at });
      return out.map((f) => numberOf(f) as number);
    });
  }
}

// Where the list's tree is changed (DESIGN.md, step 15b; S2 of step 35's untie): its nodes and items (nodes.ts), one
// transaction a change (`change`), the store's error for one not kept made the list's refusal (FolderError). Since the
// untie, a group is no place in the list: nothing here names one, and no change of the tree changes anyone's group.
import type { Store } from "../../shared/store.ts";
import { isoUtc } from "../../shared/clock.ts";
import { FolderError } from "../errors.ts";
import { kindOf, type Nodes, nodesOf, type Snapshot, type Writer } from "./nodes.ts";

/** Now (ISO, UTC), by the held clock (Python's time.time()): the clock an actor's activity is told by, which a
 * folder's `closed` is compared with. */
export type Now = () => number;

export class Kept {
  private now: Now;
  /** the tree's tables (nodes.ts): declared there */
  readonly nodes: Nodes;

  constructor(store: Store, now: Now) {
    this.now = now;
    this.nodes = nodesOf(store, now);
  }

  /** Now (ISO, UTC), by the held clock: when a folder was made, an actor filed, a folder closed. */
  nowIso(): string {
    return isoUtc(this.now());
  }

  /** The tree now, read-only, untied (nodes.ts's `read`). */
  read(): Snapshot {
    return this.nodes.read();
  }

  /** (step 35) Folder `node`'s group setting kept as `group` -- a group's name, ALONE; null: unset (its parent's). */
  setGroup(node: string, group: string | null): void {
    this.change((w) => {
      if (w.row(node)?.kind !== "folder" && node !== "all")
        throw new FolderError(`no folder ${node}: a group setting is a folder's`);
      w.put(node, { grp: group });
      if (group === null) w.prune(node);
    });
  }

  /** `fn` on the tree's nodes in one transaction. FolderError if it was not kept (the database locked past the store's
   * timeout; the untie not done yet: nodes.ts's `change`). */
  change<T>(fn: (w: Writer) => T, more: readonly string[] = []): T {
    try {
      return this.nodes.change(fn, more);
    } catch (err) {
      if (err instanceof FolderError) throw err;
      if ((err as { code?: string }).code === "ERR_SQLITE_ERROR")
        throw new FolderError(`the platform couldn't save the change (${(err as Error).message})`);
      throw err;
    }
  }
}

/** Item `item` put under node `node` (a folder or task; null: the list's top) -- an item in a task taking its task
 * there. */
export function place(w: Writer, item: string, node: string | null): void {
  const row = w.item(item);
  if (row && kindOf(row.node) === "task") w.moveTask(row.node, node);
  else w.leave(item, node);
}

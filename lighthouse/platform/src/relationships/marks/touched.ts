// What the reader TOUCHED (DESIGN.md, "Step 26", section 3; the user's choice 1): a mark kept as the reader -- the
// page's own calls and routes (the Sidebar's, the Launcher's, Chat's), never an agent's -- does something to an actor
// or a folder: an actor messaged (Chat), its question or permission answered, renamed, saved (or unsaved), moved; a
// folder renamed, moved, an actor started in it ("+") or dragged into it. Opening an actor's Chat or Terminal is not
// one. What it decides (leads.ts): a lead's folder stays while anything in it was touched, and a subagent touched is
// not closed with its lead. Kept in the platform's own database (<home>/lighthouse.db), as the other marks, so a restart
// keeps it.
// Table `touched`, one row an item touched:
//
//     group_name   the group it was touched in, as the caller knew it ("": not known)
//     item         an actor, by its channel, or a folder, "folder:<n>" (a folder's number is the home's: never used
//                  again)
//     at           when it was first touched (ISO, UTC)
//
// Read by item alone (an actor's id and a folder's number are the home's): the group is kept so an actor's row follows
// it to another group, and a group merged away (MOVE), and goes with it when it is discarded, as the other marks do.
import type { SqlDb, Store } from "../../shared/store.ts";
import { MOVE } from "../../shared/store.ts";
import { isoNow } from "../../shared/clock.ts";
import { hasTable, OWNER } from "./saved.ts";
import type { LaterTouches } from "./touch_writer.ts";

export const SCHEMA = `CREATE TABLE IF NOT EXISTS touched (
    group_name TEXT NOT NULL,
    item       TEXT NOT NULL,
    at         TEXT NOT NULL,
    PRIMARY KEY (group_name, item)
)`;

/** A folder as a touched item: "folder:<n>". */
export const folderItem = (fid: number): string => `folder:${fid}`;

/** Record the first touch in the transaction that made the user's change. */
export function markTouched(db: SqlDb, group: string, item: string, at: string): void {
  db.prepare("INSERT OR IGNORE INTO touched (group_name, item, at) VALUES (?, ?, ?)").run(group, item, at);
}

export class Touched {
  private store: Store;
  /** (the platform's: main.ts) what writes a touch off the platform's thread -- none: `touchLater` writes it now */
  later: LaterTouches | null = null;

  constructor(store: Store) {
    this.store = store;
    store.declare({ name: "touched", owner: OWNER, statements: [SCHEMA], actor: "item", merged: MOVE });
  }

  /** Every item whose touch is kept, whatever its group: empty while none ever was. */
  private kept(): Set<string> {
    return this.store.reading((db) => {
      const found = new Set<string>();
      if (!db || !hasTable(db, "touched")) return found;
      for (const r of db.prepare("SELECT item FROM touched").all() as { item: string }[]) found.add(r.item);
      return found;
    });
  }

  /** Every item touched, whatever its group: those kept, and those accepted and not written yet (`touchLater`). */
  items(): Set<string> {
    const found = this.kept();
    for (const p of this.later?.overlay() ?? []) found.add(p.item);
    return found;
  }

  /** The actors of `group` touched (by their channels; one touched where its group was not known, "", among them): the
   * agent service's question before it closes a subagent that has answered (AgentAPI's application.touched). */
  actors(group: string): string[] {
    const kept = this.store.reading((db) => {
      if (!db || !hasTable(db, "touched")) return [];
      const rows = db
        .prepare(
          "SELECT item FROM touched WHERE (group_name = ? OR group_name = '') AND item NOT LIKE 'folder:%' ORDER BY item",
        )
        .all(group) as { item: string }[];
      return rows.map((r) => r.item);
    });
    const pending = (this.later?.overlay() ?? [])
      .filter((p) => (p.group === group || p.group === "") && !p.item.startsWith("folder:"))
      .map((p) => p.item);
    return [...new Set([...kept, ...pending])].sort();
  }

  /** The items of `group` touched NOW, by the reader, kept off the platform's thread (touch_writer.ts): the moment is
   * this call's, whenever the write is made; counted as touched from now (`items`, `actors`). Never waits on the
   * database, never throws for it -> how many could not be accepted (too many pending: said by its caller). Where
   * the platform gave it no writer, written now, as `touch`. */
  touchLater(group: string | null | undefined, items: Iterable<string>): number {
    if (!this.later) {
      this.touch(group, items);
      return 0;
    }
    const at = isoNow();
    let refused = 0;
    for (const i of new Set([...items].map((x) => String(x || "").trim())))
      if (i && !this.later.add(group || "", i, at)) refused += 1;
    return refused;
  }

  /** The items (actors' channels, folders' "folder:<n>") of `group` touched now: kept from when each was first. */
  touch(group: string | null | undefined, items: Iterable<string>): void {
    const named = [...new Set([...items].map((i) => String(i || "").trim()))].filter((i) => i);
    if (!named.length) return;
    const at = isoNow();
    this.store.transaction(OWNER, ["touched"], (db) => {
      for (const i of named) markTouched(db, group || "", i, at);
    });
  }

  /** The items' marks gone, in every group (a folder gone: its own). */
  forget(items: Iterable<string>): void {
    const named = [...items].filter((i) => i);
    if (!named.length) return;
    this.later?.forget(named); // (first: one accepted and not written yet is not written after this)
    this.store.transaction(OWNER, ["touched"], (db) => {
      const out = db.prepare("DELETE FROM touched WHERE item = ?");
      for (const i of named) out.run(i);
    });
  }
}

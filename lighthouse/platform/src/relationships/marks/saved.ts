// Which actors the reader saved for later, to come back to and finish (application_layer/server/saved.py): kept in the
// platform's own database (<home>/lighthouse.db, shared/store.ts: next to hiding.ts's tables), so every platform on this
// home shows the same ones. Table `saved`, one row per actor saved:
//
//     gatherer, channel   the actor
//     at                  when it was saved (ISO, UTC)
//
// A saved actor, once closed, is listed in its folder's "saved" line (relationships/' folders), not folded away with
// the closed ones; and its gatherer is not hidden for having had nothing for a week. It stays saved until the reader
// unsaves it. Where it is in the list is relationships/': saving or unsaving it never moves it.
//
// A saved actor's process is PUT AWAY once it has been left unused (rest.ts).
import type { Store } from "../../shared/store.ts";
import { MOVE } from "../../shared/store.ts";
import { isoNow } from "../../shared/clock.ts";
import { MarkError } from "../errors.ts";
import type { SavedMarks } from "../../interfaces/relationships.ts";

export const OWNER = "relationships";
export const SCHEMA = `CREATE TABLE IF NOT EXISTS saved (
    group_name TEXT NOT NULL,
    channel    TEXT NOT NULL,
    at         TEXT NOT NULL,
    PRIMARY KEY (group_name, channel)
)`;

export class Saved {
  private store: Store;

  constructor(store: Store) {
    this.store = store;
    store.declare({ name: "saved", owner: OWNER, statements: [SCHEMA], actor: "channel", merged: MOVE });
  }

  /** {gatherer: {channel: when saved}}, read-only: {} when nothing is kept yet. */
  stored(): SavedMarks {
    return this.store.reading((db) => {
      const found: SavedMarks = {};
      if (!db || !hasTable(db, "saved")) return found;
      const rows = db.prepare("SELECT group_name, channel, at FROM saved ORDER BY group_name, at").all() as {
        group_name: string;
        channel: string;
        at: string;
      }[];
      for (const r of rows) (found[r.group_name] ??= {})[r.channel] = r.at;
      return found;
    });
  }

  /** The actor saved for later (`save`) or no longer: every one saved, after. Its folder is left as it is. */
  choose(gatherer: string, channel: string, save: boolean): SavedMarks {
    if (!gatherer || !channel) throw new MarkError("which agent?");
    this.store.transaction(OWNER, ["saved"], (db) => {
      if (save)
        // saved again: kept from when it was first
        db.prepare("INSERT OR IGNORE INTO saved (group_name, channel, at) VALUES (?, ?, ?)").run(
          gatherer,
          channel,
          isoNow(),
        );
      else db.prepare("DELETE FROM saved WHERE group_name = ? AND channel = ?").run(gatherer, channel);
    });
    return this.stored();
  }
}

export function hasTable(db: { prepare(sql: string): { get(...a: unknown[]): unknown } }, name: string): boolean {
  return db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?").get(name) !== undefined;
}

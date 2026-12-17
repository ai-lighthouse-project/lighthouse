// When the reader last looked at each actor (application_layer/server/seen.py), kept in the platform's own database
// (<home>/lighthouse.db: next to hiding's and saved's tables), so every platform on this home shows the same actors
// FINISHED (the page: done since the reader last looked) -- at either address the page is opened at (localhost,
// 127.0.0.1: each a browser storage of its own), in any browser, after a restart. Table `seen`, one row per actor
// looked at:
//
//     gatherer, channel   the actor
//     last                its latest activity (the agent layer's `last`, in seconds, the server's clock) when looked at
//     at                  when it was looked at (ISO, UTC)
//
// A row only moves forward: a look at an older `last` (a page behind the server) keeps the newer one. No table yet: no
// platform on this home has kept a look, and the page takes every actor as seen.
import type { Store } from "../../shared/store.ts";
import { MOVE } from "../../shared/store.ts";
import { isoNow } from "../../shared/clock.ts";
import { MarkError } from "../errors.ts";
import { hasTable, OWNER } from "./saved.ts";

export const SCHEMA = `CREATE TABLE IF NOT EXISTS seen (
    group_name TEXT NOT NULL,
    channel    TEXT NOT NULL,
    last       REAL NOT NULL,
    at         TEXT NOT NULL,
    PRIMARY KEY (group_name, channel)
)`;

export type SeenMarks = Record<string, Record<string, number>>;

export class Seen {
  private store: Store;

  constructor(store: Store) {
    this.store = store;
    store.declare({ name: "seen", owner: OWNER, statements: [SCHEMA], actor: "channel", merged: MOVE });
  }

  /** {gatherer: {channel: last}}, read-only: null when none was ever kept (no table yet: it is made by the first
   * look). */
  stored(): SeenMarks | null {
    return this.store.reading((db) => {
      if (!db || !hasTable(db, "seen")) return null;
      const found: SeenMarks = {};
      const rows = db.prepare("SELECT group_name, channel, last FROM seen ORDER BY group_name, channel").all() as {
        group_name: string;
        channel: string;
        last: number;
      }[];
      for (const r of rows) (found[r.group_name] ??= {})[r.channel] = r.last;
      return found;
    });
  }

  /** Each of `looked`, [gatherer, channel, last], looked at with its `last`: every one seen, after. */
  look(looked: unknown): SeenMarks {
    const at = isoNow();
    const rows: [string, string, number, string][] = [];
    for (const item of Array.isArray(looked) ? looked : []) {
      const [g, c, last] = Array.isArray(item) && item.length === 3 ? item : [null, null, null];
      if (!(g && c && typeof g === "string" && typeof c === "string") || typeof last !== "number")
        throw new MarkError("each agent looked at is [gatherer, channel, last]");
      rows.push([g, c, last, at]);
    }
    if (!rows.length) throw new MarkError("which agents?");
    this.store.transaction(OWNER, ["seen"], (db) => {
      const put = db.prepare(
        "INSERT INTO seen (group_name, channel, last, at) VALUES (?, ?, ?, ?) " +
          "ON CONFLICT (group_name, channel) DO UPDATE SET last = excluded.last, at = excluded.at " +
          "WHERE excluded.last > seen.last",
      );
      for (const r of rows) put.run(...r);
    });
    return this.stored() ?? {};
  }
}

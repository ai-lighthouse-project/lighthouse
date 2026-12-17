// Which actors have been placed once (`actor_placements`): an actor's initial filing (filing.ts's `fileInitial`,
// replayed by initial_filing.ts) is done at most once, and yields to any placement made meanwhile -- a user's move
// included, also one that leaves the actor at its group's top, where it has no row in `items`.
import type { SqlDb, Store } from "../../shared/store.ts";

export const PLACEMENTS = "actor_placements";

/** The table declared, with the triggers that claim an actor whenever a row of `items` is written for it. */
export function declarePlacements(store: Store, owner: string): void {
  store.declare({
    name: PLACEMENTS,
    owner,
    statements: [
      "CREATE TABLE IF NOT EXISTS actor_placements (actor TEXT PRIMARY KEY)",
      ...(["INSERT", "UPDATE", "DELETE"] as const).map((op) => {
        const row = op === "DELETE" ? "OLD" : "NEW";
        return `CREATE TRIGGER IF NOT EXISTS actor_placements_${op.toLowerCase()} AFTER ${op} ON items
            WHEN ${row}.item NOT LIKE 'app:%'
            BEGIN INSERT INTO actor_placements (actor) VALUES (${row}.item) ON CONFLICT (actor) DO NOTHING; END`;
      }),
    ],
  });
}

/** Claim the actor's initial filing once, in the transaction that places it -> whether this claim is the first. */
export function claimPlacement(db: SqlDb, actor: string): boolean {
  return Number(db.prepare("INSERT OR IGNORE INTO actor_placements (actor) VALUES (?)").run(actor).changes) > 0;
}

// The reader's names for gatherers (application_layer/server/titles.py), kept in the platform's own database
// (<home>/lighthouse.db), so every platform on this home shows the same: since S2 of step 35's untie, the `groups` table's
// `title` (tree/nodes.ts) -- "": none, the group's own name shown.
//
// Only what the page shows: the gatherer itself, its directory and its actors keep its name. A group merged into
// another is gone, its title with it: the other keeps its own name (nodes.ts's `groups` declaration).
import { has, type Store } from "../shared/store.ts";
import { nodesOf, OWNER as TREE } from "./tree/nodes.ts";
import { cut, oneLine } from "../shared/text.ts";
import { Mistake } from "./errors.ts";

export const OWNER = "relationships";
export const TITLE_CHARS = 80;
export class Titles {
  private store: Store;

  constructor(store: Store, now?: () => number) {
    this.store = store;
    nodesOf(store, now); // (the `groups` table declared)
  }

  stored(): Record<string, string> {
    return this.store.reading((db) => {
      const found: Record<string, string> = {};
      if (!db || !has(db, "groups")) return found;
      for (const r of db.prepare("SELECT name, title FROM groups WHERE title != '' ORDER BY name").all() as {
        name: string;
        title: string;
      }[])
        found[r.name] = r.title;
      return found;
    });
  }

  give(gatherer: string, title: string): Record<string, string> {
    if (!gatherer) throw new Mistake("which gatherer?");
    const named = cut(oneLine(title || ""), TITLE_CHARS).trim();
    const kept = named && named !== gatherer ? named : "";
    this.store.transaction(TREE, ["groups"], (db) => {
      db.prepare(
        "INSERT INTO groups (name, title) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET title = excluded.title",
      ).run(gatherer, kept);
    });
    return this.stored();
  }
}

const OVER = "coordinator_over";
const STARTS = "coordinator_starts";

export class CoordinatorOver {
  private store: Store;

  constructor(store: Store) {
    this.store = store;
    store.declare({
      name: OVER,
      owner: OWNER,
      statements: ["CREATE TABLE IF NOT EXISTS coordinator_over (agent TEXT PRIMARY KEY, over TEXT NOT NULL)"],
    }); // (no group's: an agent's id is the home's)
    store.declare({
      name: STARTS,
      owner: OWNER,
      statements: [
        "CREATE TABLE IF NOT EXISTS coordinator_starts (scope TEXT PRIMARY KEY, agent TEXT NOT NULL UNIQUE)",
      ],
    });
  }

  overs(): Record<string, string> {
    return this.assignments().over;
  }

  /** Read completed assignments and pending starts from the same database snapshot. */
  assignments(): { over: Record<string, string>; pending: Set<string> } {
    return this.store.reading((db) => {
      const over: Record<string, string> = {};
      const pending = new Set<string>();
      if (!db || !has(db, OVER)) return { over, pending };
      const starts = has(db, STARTS) ? " UNION ALL SELECT agent, scope, 1 FROM coordinator_starts" : "";
      const rows = db
        .prepare("SELECT agent, over, 0 AS pending FROM coordinator_over WHERE over != ''" + starts)
        .all() as {
        agent: string;
        over: string;
        pending: number;
      }[];
      for (const row of rows) {
        if (row.pending) pending.add(row.agent);
        else over[row.agent] = row.over;
      }
      return { over, pending };
    });
  }

  /** Claims one canonical scope across all platforms that share this database. A retry uses its same agent ID. */
  reserve(scope: string, agent: string): { agent: string; pending: boolean } {
    return this.store.transaction(OWNER, [OVER, STARTS], (db) => {
      const held = db.prepare("SELECT agent FROM coordinator_over WHERE over = ? ORDER BY agent").get(scope) as
        { agent: string } | undefined;
      if (held) return { agent: held.agent, pending: false };
      db.prepare("INSERT INTO coordinator_starts (scope, agent) VALUES (?, ?) ON CONFLICT(scope) DO NOTHING").run(
        scope,
        agent,
      );
      const row = db.prepare("SELECT agent FROM coordinator_starts WHERE scope = ?").get(scope) as { agent: string };
      return { agent: row.agent, pending: true };
    });
  }

  /** Transfer the still-current reservation to the completed scope in one transaction. Concurrent retries work too. */
  finish(scope: string, agent: string): void {
    this.store.transaction(OWNER, [OVER, STARTS], (db) => {
      const held = db.prepare("SELECT agent FROM coordinator_over WHERE over = ? ORDER BY agent").get(scope) as
        { agent: string } | undefined;
      if (held?.agent === agent) return;
      const taken = db.prepare("DELETE FROM coordinator_starts WHERE scope = ? AND agent = ?").run(scope, agent);
      if (held || !taken.changes) throw new Error("the coordinator reservation changed");
      db.prepare("INSERT INTO coordinator_over (agent, over) VALUES (?, ?)").run(agent, scope);
    });
  }

  /** Assign a folder to an existing agent. A pending start or a different assignment already owns that folder. */
  setOver(agent: string, scope: string | null): boolean {
    return this.store.transaction(OWNER, [OVER, STARTS], (db) => {
      if (scope === null) {
        db.prepare("DELETE FROM coordinator_over WHERE agent = ?").run(agent);
        return true;
      }
      if (db.prepare("SELECT 1 FROM coordinator_over WHERE agent = ? AND over = ?").get(agent, scope)) return true;
      if (
        db.prepare("SELECT 1 FROM coordinator_over WHERE over = ?").get(scope) ||
        db.prepare("SELECT 1 FROM coordinator_starts WHERE scope = ? OR agent = ?").get(scope, agent)
      )
        return false;
      db.prepare("INSERT OR REPLACE INTO coordinator_over (agent, over) VALUES (?, ?)").run(agent, scope);
      return true;
    });
  }
}

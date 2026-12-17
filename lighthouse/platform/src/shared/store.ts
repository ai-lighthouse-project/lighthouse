// The platform's own database, <home>/lighthouse.db (application_layer/server/store.py, its rules): the reader's records
// of groups and agents -- apart from the agent layer's, which keeps its own in its own folder of the home, which the
// platform never opens. The platform is lighthouse.db's only writer. Since step 38.3 the file is never opened here: each
// `read`, `write`, `transaction` is a session of the home's database service, opened by the Opener the store is given
// (main.ts gives it connections/services/db_client.ts's, a synchronous session read and written as node:sqlite's
// DatabaseSync is: `SqlDb` is what this module and the tables' code use of it). Its schema steps and their backup run
// in a session opened `long` (the service's idle limit none of theirs).
//
// Each table is declared once, by the part that owns it (`declare`: its statements, CREATE TABLE first, and its OWNER
// -- the only part that writes it; DESIGN.md, step 15, section 2, rule 4), with what becomes of its rows when what they
// name changes (the agent layer tells the platform, relationships/ hears it: `moveActors`, `mergeGroup`,
// `discardActor`): `actor`, the column naming an actor; `merged`, MOVE, DROP or a function of its own -- a table that
// names a group (a `group_name` column) must say, so one added later is decided, not forgotten. (Step 45) A table added
// needs a rule in lighthouse/core/db/scope.py too: what a copy by group, on another machine, keeps of it -- without one,
// those copies never see it (DESIGN.md's Decisions; test_db_copy_scope.py fails until it has one).
//
// A table is made when it is first written to (`write`, `transaction`), not before: "never kept" is its absence. Read
// with `read()`, read-only, null while the file does not exist, and `has()`. The file's schema has a version (PRAGMA
// user_version): the highest of the steps the owners declare (`migration`: version 2, the list's tree as one table of
// nodes, relationships/tree/nodes.ts), at least 1; each step runs on a file of an older version as it is opened for a
// write, and `upgrade()` runs them at the platform's start, so nothing is read in the old shape after it. Before a
// file holding any table is brought to a newer version, it is copied beside itself as it was, once a version
// (`backUp`: <file>.v<its version>-backup), so a step that went wrong can be undone by hand.
import fs from "node:fs";
import path from "node:path";

/** A statement prepared on a session: node:sqlite's StatementSync as this module and the tables' code use it. */
export interface SqlStatement {
  run(...params: unknown[]): { changes: number | bigint; lastInsertRowid: number | bigint };
  get(...params: unknown[]): Record<string, unknown> | undefined;
  all(...params: unknown[]): Record<string, unknown>[];
}

/** A session on the database: node:sqlite's DatabaseSync as this module and the tables' code use it (step 38.3: a
 * session of the database service, db_client.ts's SyncDb). */
export interface SqlDb {
  prepare(sql: string): SqlStatement;
  exec(sql: string): void;
  readonly isTransaction: boolean;
  close(): void;
}

/** How a session is opened: read-only or not, waiting `timeout` seconds on another's lock at most, `long` naming a
 * session the service's idle limit does not reach (a schema step, a backup). */
export type Opener = (file: string, options: { readOnly?: boolean; timeout?: number; long?: string }) => SqlDb;

/** seconds a connection waits on another's lock before it fails */
export const TIMEOUT = 8;
/** The code of the error a session's statement throws while the database service does not answer (db_client.ts's
 * DbDownError): it is not running, or is starting again. Its message says so plainly; the page is told it as it is
 * (http_answers.ts's `unavailable`), never a stack's name -- and the next call works once it is back. */
export const DB_DOWN = "ERR_DB_DOWN";
/** The code of the error a statement throws where its transaction was lost, not by its caller -- the database service
 * started again, or taken as stuck (db_client.ts's TransactionLostError): nothing of it was committed. Said to the page
 * as DB_DOWN is (http_answers.ts's `unavailable`). */
export const DB_TRANSACTION_LOST = "ERR_DB_TRANSACTION_LOST";

/** Whether `err` is a write refused because this home's data is a copy of a server's on another machine and that
 * server is not reached now (the copy service's refusal, its details {unavailable: "database"}): nothing was written,
 * reads go on, and the write works again once the server is back. A reader's own bookkeeping (a mark, a picture given)
 * is left for later then: it never fails what the reader asked for. */
export function serverNotReached(err: unknown): boolean {
  const details = (err as { details?: { unavailable?: unknown } | null } | null)?.details;
  return details?.unavailable === "database";
}

/** the version a file has with no step declared: the tables as they were first kept */
export const SCHEMA_VERSION = 1;
export const MOVE = "move";
export const DROP = "drop";
const GROUP_COLUMN = /[(,]\s*group_name\s+\w/;

export type Merged = typeof MOVE | typeof DROP | ((db: SqlDb, group: string, to: string) => void);

export interface Table {
  name: string;
  /** the part that owns it: the only one that writes it */
  owner: string;
  statements: readonly string[];
  actor?: string;
  merged?: Merged;
  onMove?: (db: SqlDb, group: string, to: string, actors: readonly string[]) => void;
  /** in place of deleting the actor's rows by `group_name` and `actor` (a table keyed without a group) */
  onDiscard?: (db: SqlDb, group: string, actor: string) => void;
  tidy?: (db: SqlDb, group: string) => void;
}

/** What a step does to a file of the version before it. */
export type Migration = (db: SqlDb) => void;

export class Store {
  readonly file: string;
  readonly tables = new Map<string, Table>();
  /** version -> its step and the part that declared it */
  private readonly steps = new Map<number, { owner: string; step: Migration }>();

  /** How a session is opened (the module doc): the database service's, as main.ts gives it. */
  private readonly open: Opener;

  constructor(file: string, open: Opener) {
    this.file = file;
    this.open = open;
  }

  /** The table declared by its owner (module doc) -> it. Error for one naming a group that does not say what a
   * merge does to it, or one declared twice. */
  declare(t: Table): Table {
    if (!t.statements.length || !t.statements[0].includes(t.name)) throw new Error(`${t.name}: its CREATE TABLE first`);
    if (t.merged === undefined && GROUP_COLUMN.test(t.statements[0]))
      throw new Error(`${t.name} names a group: say what a merge does to its rows (merged: MOVE, DROP or a function)`);
    const was = this.tables.get(t.name);
    if (was && was.owner !== t.owner) throw new Error(`${t.name} is ${was.owner}'s: ${t.owner} may not declare it`);
    this.tables.set(t.name, t);
    return t;
  }

  /** The step bringing a file to `version` from the version before, declared by `owner` (one a version). */
  migration(version: number, owner: string, step: Migration): void {
    if (version <= SCHEMA_VERSION || !Number.isInteger(version)) throw new Error(`no step to version ${version}`);
    const was = this.steps.get(version);
    if (was && was.owner !== owner) throw new Error(`version ${version} is ${was.owner}'s step`);
    this.steps.set(version, { owner, step });
  }

  /** The version a file is brought to: the highest step's. */
  get version(): number {
    return Math.max(SCHEMA_VERSION, ...this.steps.keys());
  }

  /** A file of an older version brought to `version` now (its steps run, in one transaction); nothing while the file
   * does not exist (a new home's is made at its first write, at the version). At the platform's start. -> null, or
   * why its steps were not run now (said by its caller). */
  upgrade(): string | null {
    if (!fs.existsSync(this.file)) return null;
    let db: SqlDb;
    try {
      db = this.open(this.file, { timeout: TIMEOUT, long: "lighthouse.db's schema steps, at the platform's start" });
    } catch (err) {
      // The home's data a copy, its server away: the platform starts all the same, on the copy as it is. Its schema
      // steps are the server's to run (a copy is never written here, and does not carry the file's version: it cannot
      // be checked either); they run at the first write once the server is back (`write`'s `prepare`).
      if (!serverNotReached(err)) throw err;
      return `${path.basename(this.file)}'s schema steps not checked at the start: ${(err as Error).message}`;
    }
    try {
      this.prepare(db, []);
    } finally {
      db.close();
    }
    return null;
  }

  /** The database, read-only; null while the file does not exist. */
  read(): SqlDb | null {
    if (!fs.existsSync(this.file)) return null;
    return this.open(this.file, { readOnly: true, timeout: TIMEOUT });
  }

  /** The database for a change by `owner` (autocommit): brought to SCHEMA_VERSION, and `tables` made, first --
   * each the owner's own (rule 4: only its owner writes a table). */
  write(owner: string, ...tables: string[]): SqlDb {
    for (const name of tables) {
      const t = this.tables.get(name);
      if (!t) throw new Error(`${name}: no such table declared`);
      if (t.owner !== owner) throw new Error(`${name} is ${t.owner}'s: ${owner} may not write it`);
    }
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const db = this.open(this.file, { timeout: TIMEOUT });
    try {
      this.prepare(db, tables);
    } catch (err) {
      db.close();
      throw err;
    }
    return db;
  }

  /** `fn` given `write(owner, ...tables)` in a transaction of its own (BEGIN IMMEDIATE): committed at the end, rolled
   * back if it throws; the connection closed after. */
  transaction<T>(owner: string, tables: string[], fn: (db: SqlDb) => T): T {
    const db = this.write(owner, ...tables);
    try {
      db.exec("BEGIN IMMEDIATE");
      try {
        const got = fn(db);
        db.exec("COMMIT");
        return got;
      } catch (err) {
        if (db.isTransaction) db.exec("ROLLBACK");
        throw err;
      }
    } finally {
      db.close();
    }
  }

  /** `fn` given the database read-only (null while the file does not exist), closed after. */
  reading<T>(fn: (db: SqlDb | null) => T): T {
    const db = this.read();
    try {
      return fn(db);
    } finally {
      db?.close();
    }
  }

  /** `fn` given the database in a transaction of its own (BEGIN IMMEDIATE), no table made -- for what the agent layer
   * tells of (`moveActors`, `mergeGroup`, `discardActor`): each table's rows changed as its owner's declaration says,
   * the declaration the owner's word for it (rule 4). Committed at the end, rolled back if it throws. */
  told<T>(fn: (db: SqlDb) => T): T {
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const db = this.open(this.file, { timeout: TIMEOUT });
    try {
      this.prepare(db, []);
      db.exec("BEGIN IMMEDIATE");
      try {
        const got = fn(db);
        db.exec("COMMIT");
        return got;
      } catch (err) {
        if (db.isTransaction) db.exec("ROLLBACK");
        throw err;
      }
    } finally {
      db.close();
    }
  }

  // -- what the agent layer tells of (store.py's; relationships/ hears it: its application.* answers), each in `told`'s
  //    transaction

  /** The declared tables the file has, as they were declared. */
  private present(db: SqlDb): Table[] {
    return [...this.tables.values()].filter((t) => has(db, t.name));
  }

  /** Each changed table's `tidy` for `groups`, once every table has changed: what one table's tidy reads of another
   * (tasks': `tasked` and `tasks`) is then as the change left it, whatever order the tables were declared in. */
  private tidy(db: SqlDb, changed: readonly Table[], groups: readonly string[]): void {
    for (const t of changed) if (t.tidy) for (const g of groups) t.tidy(db, g);
  }

  /** The rows of `actors` (channels, and app instances as "app:<id>") moved from the group `group` to `to`, in every
   * table that keeps any, each replacing the one `to` has of it already (one made there meanwhile: never the move
   * refused halfway, nor a row twice); a table's `onMove` does instead what it needs; then each changed table's `tidy`
   * of both groups (a task `to` had made of them, left with none: gone). */
  moveActors(db: SqlDb, group: string, to: string, actors: readonly string[]): void {
    if (!actors.length) return;
    const marks = actors.map(() => "?").join(", ");
    const changed: Table[] = [];
    for (const t of this.present(db)) {
      if (t.onMove) t.onMove(db, group, to, actors);
      else if (t.actor)
        db.prepare(
          `UPDATE OR REPLACE ${t.name} SET group_name = ? WHERE group_name = ? AND ${t.actor} IN (${marks})`,
        ).run(to, group, ...actors);
      else continue;
      changed.push(t);
    }
    this.tidy(db, changed, [group, to]);
  }

  /** Every table's rows of the group `group`, merged into `to`, as each says: MOVE (its rows to the other group's
   * name, replacing as a move does), DROP (the group is gone: so are they), or a function of its own. */
  mergeGroup(db: SqlDb, group: string, to: string): void {
    const changed: Table[] = [];
    for (const t of this.present(db)) {
      if (t.merged === MOVE)
        db.prepare(`UPDATE OR REPLACE ${t.name} SET group_name = ? WHERE group_name = ?`).run(to, group);
      else if (t.merged === DROP) db.prepare(`DELETE FROM ${t.name} WHERE group_name = ?`).run(group);
      else if (typeof t.merged === "function") t.merged(db, group, to);
      else continue;
      changed.push(t);
    }
    this.tidy(db, changed, [to]);
  }

  /** Every row kept of the actor `actor` of `group`, gone: each table with an `actor` column loses its rows. */
  discardActor(db: SqlDb, group: string, actor: string): void {
    const changed: Table[] = [];
    for (const t of this.present(db)) {
      if (t.onDiscard) {
        t.onDiscard(db, group, actor);
        changed.push(t);
        continue;
      }
      if (!t.actor) continue;
      db.prepare(`DELETE FROM ${t.name} WHERE group_name = ? AND ${t.actor} = ?`).run(group, actor);
      changed.push(t);
    }
    this.tidy(db, changed, [group]);
  }

  private prepare(db: SqlDb, tables: readonly string[]): void {
    const wanted = tables.map((t) => this.tables.get(t) as Table);
    const to = this.version;
    if (version(db) >= to) {
      if (!wanted.length) return;
      const names = [...new Set(tables)];
      const found = db
        .prepare(
          `SELECT count(*) AS n FROM sqlite_master WHERE type = 'table' AND name IN (${names.map(() => "?").join(",")})`,
        )
        .get(...names) as { n: number };
      if (found.n === names.length) return;
    }
    backUp(db, this.file, to);
    db.exec("BEGIN IMMEDIATE"); // another process's, meanwhile: seen as done
    try {
      const was = version(db);
      for (let step = was + 1; step <= to; step++) this.steps.get(step)?.step(db);
      if (was < to) db.exec(`PRAGMA user_version = ${to}`);
      for (const t of wanted) if (!has(db, t.name)) for (const statement of t.statements) db.exec(statement);
      db.exec("COMMIT");
    } catch (err) {
      if (db.isTransaction) db.exec("ROLLBACK");
      throw err;
    }
  }
}

/** The path a file of version `was` is copied to before a step brings it newer. */
export const backupOf = (file: string, was: number): string => `${file}.v${was}-backup`;

/** `db` (the file `file`), of a version below `to` and holding a table, copied as it is to `backupOf(file, its
 * version)` -- not again where that copy is there already (a step tried before, or another process's) -- before its
 * steps run. A new file (no table yet) is not copied. */
export function backUp(db: SqlDb, file: string, to: number): void {
  const was = version(db);
  if (was >= to || file === ":memory:") return;
  if (!db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").get()) return;
  const copy = backupOf(file, was);
  if (fs.existsSync(copy)) return;
  db.exec(`VACUUM INTO '${copy.replace(/'/g, "''")}'`);
}

export function version(db: SqlDb): number {
  return Number((db.prepare("PRAGMA user_version").get() as { user_version: number }).user_version);
}

export function has(db: SqlDb, name: string): boolean {
  return db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?").get(name) !== undefined;
}

export function columns(db: SqlDb, name: string): string[] {
  return (db.prepare(`PRAGMA table_info(${name})`).all() as { name: string }[]).map((r) => r.name);
}

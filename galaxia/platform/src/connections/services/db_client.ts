/**
 * The database service's synchronous client, for the platform (DESIGN.md, step 38; the service:
 * galaxia/core/db/server.py, its interface db.json; Python's client: galaxia/core/db/client.py). The platform uses
 * galaxia.db through node:sqlite's synchronous calls -- a DatabaseSync made with `{readOnly, timeout}`, `prepare(sql)`
 * then `run` / `get` / `all`, `exec`, `isTransaction`, `close` -- and so does this client, over the service's socket:
 * rows as node:sqlite gives them (objects of no prototype, a blob a Uint8Array), errors with SQLite's words and its
 * `code` ("ERR_SQLITE_ERROR"), `errcode` and `errstr`. So the platform's code above it does not change (phase 3).
 *
 * SYNCHRONOUS. A call blocks the thread that makes it, as node:sqlite's do: a worker thread (one a process, made on
 * the first call, never keeping the process alive) holds the connection to the service and makes each request; the
 * caller waits on a shared counter (Atomics.wait) until the worker has posted the answer, then takes it off a message
 * port (receiveMessageOnPort). Its cost is a local round trip a call: measured beside node:sqlite's
 * (test/db_client.test.ts).
 *
 * SESSIONS AND WRITES, as Python's client: each SyncDb a session of the service; each write -- a transaction's BEGIN
 * and COMMIT, or a write run on its own -- carries an id the service records with its commit, so an answer lost (the
 * service died, or started again) is resolved by asking `committed`, never by writing twice. Outside a transaction a
 * lost statement is run again (a write only once the service says it was not committed); inside one, it throws
 * TransactionLostError -- unless it was the COMMIT and the service says it was committed.
 *
 * DOWN. While the service does not answer, a call throws DbDownError at once (within RECONNECT_WAIT_MS: the platform's
 * thread is never held longer), its words plain; the next call tries again, and works once the service is back.
 *
 * STUCK. A service that takes a call and never answers it -- alive, its socket open, so nothing says it is down -- holds
 * the platform's only thread no longer than the call's wait (`answerWait`): the session's own wait for the write lock
 * (`timeout`) and STATEMENT_GRACE_MS more, 15 s as the store opens its sessions (galaxia.db is small: its slowest
 * statement takes milliseconds); LONG_WAIT_MS for a session opened `long` (the schema steps at the platform's start).
 * Then the call throws DbDownError, its words plain ("has not answered for 15 s: it is stuck or overloaded"; a write's
 * saying whether it was saved is not known) -- TransactionLostError inside a transaction, which is rolled back, nothing
 * of it saved -- and every call after it throws DbDownError at once, waiting on nothing, until the service answers
 * again: the worker drops the connection (the service closes its sessions, so their transactions are rolled back and
 * the write lock let go) and asks the service again, off the platform's thread, every PROBE_EVERY_MS (db_worker.ts).
 * Deadlines on the monotonic clock (a machine's sleep is no wait).
 */
import { randomUUID } from "node:crypto";
import path from "node:path";
import { MessageChannel, type MessagePort, receiveMessageOnPort, Worker } from "node:worker_threads";
import { dataFolder, refusedHome, socketPath } from "../../shared/home_folder.ts";
import { DB_DOWN, DB_TRANSACTION_LOST } from "../../shared/store.ts";
import { workerMain } from "./db_worker.ts";

export const INTERFACE = "db";
export const VERSION = "1.0";
export const ENV = "GALAXIA_DB_SOCKET";
/** how long a call waits for the service to answer again before DbDownError */
export const RECONNECT_WAIT_MS = 1000;
/** how long a service found down is tried once a call, not waited for */
export const DOWN_MEMORY_MS = 2000;
/** how long a connection's hello is waited for (a service that accepts and never answers: down) */
const HELLO_WAIT_MS = 2000;
/** how long a lost write's outcome is waited for: the service started again */
export const OUTCOME_WAIT_MS = 10_000;
/** how long a call's answer is waited for past the session's own wait for the write lock: then the service is taken as
 * stuck (the file's doc) */
export const STATEMENT_GRACE_MS = 7000;
/** ... a `long` session's call (the schema steps at the platform's start, a backup) */
export const LONG_WAIT_MS = 120_000;
/** how long a session's close is waited for */
const CLOSE_WAIT_MS = 2000;
/** while the service is taken as stuck: how often the worker asks it again, and how long each ask waits */
export const PROBE_EVERY_MS = 1000;
const PROBE_WAIT_MS = 1000;
/** the turn's wait a session asks for by default: node:sqlite's `timeout`, as the store gives it (ms) */
const DEFAULT_TIMEOUT_MS = 8000;

/** How long a session's call is waited for (the file's doc, STUCK): its wait for the write lock and STATEMENT_GRACE_MS
 * more, or LONG_WAIT_MS for one opened `long`. */
export function answerWait(o: { timeout?: number; long?: string }): number {
  return o.long ? LONG_WAIT_MS : (o.timeout ?? DEFAULT_TIMEOUT_MS) + STATEMENT_GRACE_MS;
}

const DML = new Set(["INSERT", "UPDATE", "DELETE", "REPLACE", "WITH"]);
const ENDS = new Set(["COMMIT", "END"]);

/** The service does not answer: it is not running, or is starting again. */
export class DbDownError extends Error {
  readonly code = DB_DOWN;
}

/** The transaction was rolled back, not by its client: nothing of it was committed; run it again. */
export class TransactionLostError extends Error {
  readonly code = DB_TRANSACTION_LOST;
}

/** An SQLite error, as node:sqlite throws one. */
export class SqliteError extends Error {
  readonly code = "ERR_SQLITE_ERROR";
  readonly errcode: number;
  readonly errstr: string;
  /** What the service said of its refusal beyond SQLite's words ({unavailable: "database"}: store.ts's
   * `serverNotReached`). */
  readonly details: { unavailable?: string };
  constructor(message: string, errcode: number, errstr: string, details: { unavailable?: string } = {}) {
    super(message);
    this.errcode = errcode;
    this.errstr = errstr;
    this.details = details;
  }
}

// -------------------------------------------------------------------------------------------- statements' words

const LEAD = /^(?:\s+|--[^\n]*(?:\n|$)|\/\*[\s\S]*?(?:\*\/|$))*/;

/** A statement's first word, upper case ("" for none), its leading spaces and comments passed over. */
export function keyword(sql: string): string {
  const lead = LEAD.exec(sql);
  const rest = sql.slice(lead ? lead[0].length : 0);
  const word = /^[A-Za-z]+/.exec(rest);
  return word ? word[0].toUpperCase() : "";
}

/** The savepoint a SAVEPOINT or RELEASE statement names, as SQLite compares them. */
export function savepointName(sql: string): string | null {
  const lead = LEAD.exec(sql);
  const rest = sql.slice(lead ? lead[0].length : 0);
  const m = /^[A-Za-z]+\s*(?:SAVEPOINT\s+)?("[^"]*"|`[^`]*`|\[[^\]]*\]|[A-Za-z_][A-Za-z0-9_]*)/i.exec(rest);
  if (!m) return null;
  let name = m[1];
  if ('"`['.includes(name[0])) name = name.slice(1, -1);
  return name.toLowerCase();
}

/** Whether `sql` holds more than one statement (a `;` outside quotes and comments, with more after it). */
export function isScript(sql: string): boolean {
  let i = 0;
  const n = sql.length;
  while (i < n) {
    const c = sql[i];
    if (c === "'" || c === '"' || c === "`") {
      const end = sql.indexOf(c, i + 1);
      i = end < 0 ? n : end + 1;
    } else if (c === "[") {
      const end = sql.indexOf("]", i + 1);
      i = end < 0 ? n : end + 1;
    } else if (c === "-" && sql[i + 1] === "-") {
      const end = sql.indexOf("\n", i);
      i = end < 0 ? n : end + 1;
    } else if (c === "/" && sql[i + 1] === "*") {
      const end = sql.indexOf("*/", i + 2);
      i = end < 0 ? n : end + 2;
    } else if (c === ";") {
      return keyword(sql.slice(i + 1)) !== "";
    } else i++;
  }
  return false;
}

// -------------------------------------------------------------------------------------------- values

type Json = null | boolean | number | string | Json[] | { [k: string]: Json };

function valueOut(v: unknown): Json {
  if (v === undefined || v === null) return null;
  if (v instanceof Uint8Array) return { $b: Buffer.from(v.buffer, v.byteOffset, v.byteLength).toString("base64") };
  if (typeof v === "bigint") {
    if (v > BigInt(Number.MAX_SAFE_INTEGER) || v < BigInt(Number.MIN_SAFE_INTEGER))
      throw new RangeError("a parameter's bigint is past what the database service carries exactly");
    return Number(v);
  }
  if (typeof v === "number" && !Number.isFinite(v)) return { $f: Number.isNaN(v) ? "nan" : v > 0 ? "inf" : "-inf" };
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number" || typeof v === "string") return v;
  throw new TypeError(`a parameter of type ${typeof v} is not one SQLite takes`);
}

function valueIn(v: Json): unknown {
  if (v !== null && typeof v === "object" && !Array.isArray(v)) {
    if (typeof v.$b === "string") return new Uint8Array(Buffer.from(v.$b, "base64"));
    if (typeof v.$f === "string") return v.$f === "nan" ? NaN : v.$f === "inf" ? Infinity : -Infinity;
  }
  return v;
}

/** node:sqlite's parameters -- positional, or an object of named ones first -- as the service takes them. */
function paramsOut(params: unknown[]): Json {
  if (params.length && params[0] !== null && typeof params[0] === "object" && !(params[0] instanceof Uint8Array)) {
    const named: Record<string, Json> = {};
    for (const [k, v] of Object.entries(params[0] as Record<string, unknown>))
      named[k.replace(/^[$:@]/, "")] = valueOut(v);
    return named;
  }
  return params.map(valueOut);
}

interface Answer {
  id: number;
  value?: unknown;
  down?: string;
  lost?: string;
  stuck?: boolean;
  error?: string;
  message?: string;
  details?: Record<string, unknown>;
}

const WAKE = 0;
const STUCK = 1;

/** One a process (and socket): the worker, and the waiting on it. `signal`: [WAKE] counted up by the worker as it
 * answers, [STUCK] set while the service is taken as stuck (the file's doc). */
class Bridge {
  private worker: Worker | null = null;
  private port: MessagePort | null = null;
  private readonly signal = new Int32Array(new SharedArrayBuffer(8));
  private next = 0;
  private downUntil = 0;
  private stuckAt = 0;
  readonly socket: string;

  constructor(socket: string) {
    this.socket = socket;
  }

  private start(): void {
    if (this.worker) return;
    const { port1, port2 } = new MessageChannel();
    this.worker = new Worker(`(${workerMain.toString()})()`, {
      eval: true,
      workerData: {
        signal: this.signal,
        port: port1,
        socket: this.socket,
        interfaceName: INTERFACE,
        version: VERSION,
        helloMs: HELLO_WAIT_MS,
        probeEveryMs: PROBE_EVERY_MS,
        probeWaitMs: PROBE_WAIT_MS,
      },
      transferList: [port1],
    });
    this.worker.unref();
    this.worker.on("error", () => this.stopped());
    this.worker.on("exit", () => this.stopped());
    port2.unref();
    this.port = port2;
  }

  private stopped(): void {
    this.worker = null;
    this.port = null;
    Atomics.store(this.signal, STUCK, 0); // (a new worker connects afresh)
  }

  /** How long the service has gone unanswered (ms), while it is taken as stuck; else null. */
  stuckFor(): number | null {
    if (Atomics.load(this.signal, STUCK) === 0) {
      this.stuckAt = 0;
      return null;
    }
    if (!this.stuckAt) this.stuckAt = performance.now();
    return performance.now() - this.stuckAt;
  }

  /** `op` answered, the calling thread waiting for it (the file's doc): {stuck} past `timeoutMs`. */
  call(op: string, args: unknown, timeoutMs: number, file?: string): Answer {
    this.start();
    const port = this.port as MessagePort;
    const id = ++this.next;
    let seen = Atomics.load(this.signal, WAKE);
    (this.worker as Worker).postMessage({ id, op, args, timeoutMs, file });
    const asked = performance.now();
    const deadline = asked + HELLO_WAIT_MS + timeoutMs + 1000; // (a new connection's hello, its own wait, then the call's)
    for (;;) {
      for (let got = receiveMessageOnPort(port); got; got = receiveMessageOnPort(port)) {
        const a = got.message as Answer;
        if (a.id !== id) continue;
        if (a.stuck) this.stuckAt = asked;
        return a;
      }
      const left = deadline - performance.now();
      if (left <= 0) {
        void this.worker?.terminate(); // (its worker not answering either: a new one for the next call)
        this.stopped();
        return { id, lost: `no answer in ${timeoutMs} ms`, stuck: true };
      }
      Atomics.wait(this.signal, WAKE, seen, left);
      seen = Atomics.load(this.signal, WAKE);
    }
  }

  /** `op` asked once the service answers: DbDownError past RECONNECT_WAIT_MS -- or after one try, while it was
   * found down a moment ago (a try costs no wait where nothing listens: the platform's thread is not held again) --
   * and at once while it is taken as stuck. */
  connected(op: string, args: unknown, timeoutMs: number, waitMs = RECONNECT_WAIT_MS, file?: string): Answer {
    const unanswered = this.stuckFor();
    if (unanswered !== null) throw stuckError(this.socket, unanswered);
    const once = Date.now() < this.downUntil && waitMs <= RECONNECT_WAIT_MS;
    const end = once ? 0 : Date.now() + waitMs;
    for (;;) {
      const a = this.call(op, args, timeoutMs, file);
      if (a.down === undefined) {
        this.downUntil = 0;
        return a;
      }
      if (Date.now() >= end) {
        this.downUntil = Date.now() + DOWN_MEMORY_MS;
        throw down(this.socket, a.down);
      }
      sleep(50);
    }
  }
}

function sleep(ms: number): void {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function down(socket: string, why: string): DbDownError {
  return new DbDownError(
    `the database service does not answer at ${socket} (${why}): it is not running, or is starting again -- ` +
      "Galaxia's supervisor starts it again by itself; try again in a moment",
  );
}

/** what a write whose answer never came is said with */
const NOT_KNOWN = "whether this change was saved is not known";

function stuckWords(socket: string, ms: number): string {
  return `the database service at ${socket} has not answered for ${Math.round(ms / 1000)} s: it is stuck or overloaded`;
}

function stuckError(socket: string, ms: number, also?: string): DbDownError {
  return new DbDownError(
    `${stuckWords(socket, ms)}${also ? `; ${also}` : ""} -- Galaxia starts it again if it stays stuck (its watch, ` +
      "galaxia/core/db/watch.py); try again in a moment",
  );
}

const bridges = new Map<string, Bridge>();

function bridgeOf(socket: string): Bridge {
  let b = bridges.get(socket);
  if (!b) bridges.set(socket, (b = new Bridge(socket)));
  return b;
}

/** Where the service is: GALAXIA_DB_SOCKET, else run/db.sock of the home's data folder (home_folder.ts's `dataFolder`:
 * the home itself, but for an instance, whose data is its server's; its home: `home`, else the database's folder --
 * agents/'s parent for the agent layer's) -- or, where that path is too long for a socket, the temporary folder's file
 * the log service serves it at (home_folder.ts's `socketPath`): Python's client.py `socket_for` (home.py's
 * `db_socket`), the same rule. */
export function socketFor(file: string, home?: string, env: NodeJS.ProcessEnv = process.env): string {
  const named = (env[ENV] || "").trim();
  if (named) {
    const why = refusedHome(path.dirname(named), env); // (under tests, never a socket in the user's own: home_folder.ts)
    if (why) throw new Error(`${named} (${ENV}): ${why}`);
    return named;
  }
  let h = home;
  if (!h) {
    const folder = path.dirname(path.resolve(file));
    h = path.basename(folder) === "agents" ? path.dirname(folder) : folder;
  }
  return socketPath(dataFolder(h), "db.sock");
}

/** The platform store's Opener (shared/store.ts; step 38.3): each of its sessions one of the service's, `timeout` in
 * seconds as the store says it. */
export function serviceOpener(file: string, o: { readOnly?: boolean; timeout?: number; long?: string }): SyncDb {
  return new SyncDb(file, { readOnly: o.readOnly, timeout: (o.timeout ?? 8) * 1000, long: o.long, name: "galaxia.db" });
}

// -------------------------------------------------------------------------------------------- the database

class Lost extends Error {}
class Gone extends Error {}
class Stuck extends Error {}

export interface OpenOptions {
  /** read-only (node:sqlite's `readOnly`) */
  readOnly?: boolean;
  /** how long a statement waits for the write lock, ms (node:sqlite's `timeout`) */
  timeout?: number;
  /** how long a call's answer is waited for, ms: answerWait's by default (the file's doc, STUCK) */
  wait?: number;
  /** why its transactions may stay open, idle, while others wait (a migration, the list's conversion) */
  long?: string;
  /** other databases of the home attached under names */
  attach?: { db: string; as: string; write?: boolean }[];
  home?: string;
  socket?: string;
  name?: string;
}

interface Ran {
  columns: string[] | null;
  rows: Json[][];
  cursor: number | null;
  rowcount: number | null;
  lastrowid: number | null;
  changes: number;
  in_transaction: boolean;
}

/** A session of the service, used as node:sqlite's DatabaseSync is (the file's doc). */
export class SyncDb {
  readonly file: string;
  readonly socket: string;
  private readonly bridge: Bridge;
  private readonly opts: Record<string, unknown>;
  private readonly wait: number;
  private sid: number | null = null;
  private inTx = false;
  private txid: string | null = null;
  private openedBy: string | null = null;
  private closed = false;

  constructor(file: string, options: OpenOptions = {}) {
    this.file = path.resolve(file);
    this.socket = options.socket || socketFor(this.file, options.home);
    this.bridge = bridgeOf(this.socket);
    this.wait = options.wait ?? answerWait(options);
    this.opts = {
      db: this.file,
      write: !options.readOnly,
      long: options.long || "",
      timeout: (options.timeout ?? DEFAULT_TIMEOUT_MS) / 1000,
      name: options.name || "platform",
      attach: (options.attach || []).map((a) => ({ db: path.resolve(a.db), as: a.as, write: !!a.write })),
    };
    this.open();
  }

  get isOpen(): boolean {
    return !this.closed;
  }

  get isTransaction(): boolean {
    return this.inTx;
  }

  prepare(sql: string): SyncStatement {
    this.check();
    return new SyncStatement(this, sql);
  }

  exec(sql: string): void {
    this.check();
    if (isScript(sql)) this.statement(sql, null, true);
    else this.statement(sql, [], false);
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    const sid = this.sid;
    this.sid = null;
    this.inTx = false;
    if (sid !== null && this.bridge.stuckFor() === null) {
      try {
        this.bridge.call("close", { session: sid }, CLOSE_WAIT_MS, this.file);
      } catch {
        // (its session ends with the connection anyway)
      }
    }
  }

  private check(): void {
    if (this.closed) throw new Error("database is not open");
  }

  private ask(op: string, args: Record<string, unknown>, waitMs?: number): unknown {
    let a = this.bridge.connected(op, args, this.wait, waitMs, this.file);
    const until = performance.now() + 30_000;
    while (a.error === "refused" && a.details?.server_move === true) {
      const left = until - performance.now();
      if (left <= 0) break;
      sleep(Math.min(left, 100));
      a = this.bridge.connected(op, args, this.wait, Math.max(0, until - performance.now()), this.file);
    }
    if (a.stuck) throw new Stuck(a.lost ?? "");
    if (a.lost !== undefined) throw new Lost(a.lost);
    if (a.error === "lost") throw new Lost(a.message || "the upstream connection ended");
    if (a.error !== undefined) {
      const d = a.details || {};
      if (d.sqlite)
        throw new SqliteError(
          a.message || "",
          typeof d.errorcode === "number" ? d.errorcode : 1,
          typeof d.errorname === "string" ? d.errorname : String(d.sqlite),
          typeof d.unavailable === "string" ? { unavailable: d.unavailable } : {},
        );
      if (d.lost) throw new Gone(a.message || "its session ended");
      if (d.rolled_back) {
        this.txOver();
        throw new TransactionLostError(a.message || "rolled back by the database service");
      }
      throw new SqliteError(`the database service refused ${op}: ${a.message}`, 1, String(a.error));
    }
    return a.value;
  }

  private open(): void {
    const end = Date.now() + RECONNECT_WAIT_MS;
    for (;;) {
      try {
        const got = this.ask("open", this.opts) as { session: number };
        this.sid = got.session;
        return;
      } catch (e) {
        if (e instanceof Stuck) throw stuckError(this.socket, this.bridge.stuckFor() ?? this.wait);
        if (!(e instanceof Lost || e instanceof Gone) || Date.now() >= end) {
          if (e instanceof Lost || e instanceof Gone) throw down(this.socket, e.message);
          throw e;
        }
      }
    }
  }

  private txOver(): void {
    this.inTx = false;
    this.txid = null;
    this.openedBy = null;
  }

  /** A lost write's outcome, as the service recorded it -- DbDownError, saying it is not known, where it does not
   * answer. */
  private outcome(txid: string): { committed: boolean; rowcount: number | null; lastrowid: number | null } {
    let got: { committed: boolean; rowcount: number | null; lastrowid: number | null; settling: boolean };
    try {
      got = this.ask("committed", { db: this.file, txid }, OUTCOME_WAIT_MS) as typeof got;
    } catch (e) {
      if (e instanceof Stuck) throw stuckError(this.socket, this.bridge.stuckFor() ?? this.wait, NOT_KNOWN);
      if (e instanceof Lost || e instanceof Gone) throw down(this.socket, `${e.message}; ${NOT_KNOWN}`);
      if (e instanceof DbDownError) throw new DbDownError(`${e.message} (${NOT_KNOWN})`);
      throw e;
    }
    if (got.settling)
      throw new SqliteError("the database service is still settling a write whose answer was lost", 5, "SQLITE_BUSY");
    return got;
  }

  /** One statement, its loss handled (the file's doc): the service's answer. */
  statement(sql: string, params: Json | null, script: boolean): Ran {
    this.check();
    const kw = script ? "" : keyword(sql);
    const wasIn = this.inTx;
    let txid: string | null = null;
    let ends = false;
    if (!script) {
      if (!wasIn) {
        if (kw === "BEGIN" || kw === "SAVEPOINT" || DML.has(kw)) txid = randomUUID().replace(/-/g, "");
      } else {
        ends = ENDS.has(kw) || (kw === "RELEASE" && this.openedBy !== null && savepointName(sql) === this.openedBy);
        if (ends) txid = this.txid;
      }
    }
    const args: Record<string, unknown> = { sql, params, many: false, script, txid, page: 1_000_000 };
    const unanswered = this.bridge.stuckFor();
    if (wasIn && unanswered !== null) {
      // (its connection dropped as the service was taken as stuck: the service rolls its transaction back)
      this.txOver();
      this.sid = null;
      throw this.stuckLost(unanswered);
    }
    let got: Ran;
    for (let tries = 1; ; tries++) {
      try {
        if (this.sid === null) {
          if (wasIn) throw new Gone("its session ended");
          this.open();
        }
        args.session = this.sid;
        got = this.ask("run", args) as Ran;
        break;
      } catch (e) {
        if (!(e instanceof Lost || e instanceof Gone || e instanceof Stuck)) throw e;
        this.sid = null;
        if (e instanceof Stuck) {
          const unheard = this.bridge.stuckFor() ?? this.wait;
          if (wasIn) this.txOver();
          if (wasIn && !ends) throw this.stuckLost(unheard);
          throw stuckError(this.socket, unheard, ends || (txid && DML.has(kw)) ? NOT_KNOWN : undefined);
        }
        const lost = e instanceof Lost;
        if (wasIn) {
          this.txOver();
          if (ends && txid && lost && this.outcome(txid).committed) return this.asAnswer(-1, null);
          throw new TransactionLostError(
            `the database service lost this transaction (${e.message}): nothing of it was committed; run it again`,
          );
        }
        if (lost && txid && DML.has(kw)) {
          const done = this.outcome(txid);
          if (done.committed) return this.asAnswer(done.rowcount, done.lastrowid);
        }
        if (tries >= 3) throw down(this.socket, `lost ${tries} times: ${e.message}`);
      }
    }
    const nowIn = !!got.in_transaction;
    if (nowIn && !wasIn) {
      this.txid = txid;
      this.openedBy = kw === "SAVEPOINT" ? savepointName(sql) : null;
    }
    if (!nowIn) this.txOver();
    this.inTx = nowIn;
    return got;
  }

  private stuckLost(unanswered: number): TransactionLostError {
    return new TransactionLostError(
      `${stuckWords(this.socket, unanswered)}: this transaction was rolled back, nothing of it saved -- ` +
        "run it again in a moment",
    );
  }

  private asAnswer(rowcount: number | null, lastrowid: number | null): Ran {
    return { columns: null, rows: [], cursor: null, rowcount, lastrowid, changes: 0, in_transaction: false };
  }
}

/** A prepared statement, used as node:sqlite's StatementSync is: each call one round trip, every row in its answer. */
export class SyncStatement {
  private readonly db: SyncDb;
  readonly sourceSQL: string;

  constructor(db: SyncDb, sourceSQL: string) {
    this.db = db;
    this.sourceSQL = sourceSQL;
  }

  private ran(params: unknown[]): Ran {
    return this.db.statement(this.sourceSQL, paramsOut(params), false);
  }

  run(...params: unknown[]): { changes: number; lastInsertRowid: number } {
    const r = this.ran(params);
    return { changes: r.rowcount !== null && r.rowcount >= 0 ? r.rowcount : 0, lastInsertRowid: r.lastrowid ?? 0 };
  }

  get(...params: unknown[]): Record<string, unknown> | undefined {
    const r = this.ran(params);
    return r.columns && r.rows.length ? rowOf(r.columns, r.rows[0]) : undefined;
  }

  all(...params: unknown[]): Record<string, unknown>[] {
    const r = this.ran(params);
    const cols = r.columns;
    return cols ? r.rows.map((row) => rowOf(cols, row)) : [];
  }
}

function rowOf(columns: string[], values: Json[]): Record<string, unknown> {
  const row = Object.create(null) as Record<string, unknown>;
  columns.forEach((c, i) => {
    row[c] = valueIn(values[i]);
  });
  return row;
}

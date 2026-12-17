// The database service's synchronous client (src/connections/services/db_client.ts; DESIGN.md, step 38) against a
// service that takes a call and never answers it -- alive, its socket open -- or answers late: the platform's thread
// held no longer than the call's wait, the error plain (DbDownError; TransactionLostError inside a transaction; a write
// said not known to be saved), every call after it failed at once while the service is stuck, the connection dropped,
// and the client working again once the service answers (its worker asking, off the caller's thread). The service is a
// fake on a worker thread of this process (the caller's thread waits in Atomics.wait meanwhile), so no Python is needed:
// the real service's behaviour is db_client.test.ts's.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Worker } from "node:worker_threads";
import {
  answerWait,
  DbDownError,
  LONG_WAIT_MS,
  SyncDb,
  TransactionLostError,
} from "../src/connections/services/db_client.ts";
import { unavailable } from "../src/shared/http_answers.ts";

const MODE = 0;
const CLOSES = 1;
const PROBES = 2;
const HEALTHY = 0;
const MUTE = 2;

/** The fake service's code (a worker of `eval`, as db_worker.ts's is): utils/rpc's frames on `sock`; what it answers
 * by ctl[MODE] -- 0 every call, 1 stuck (its hello alone), 2 mute (nothing), 3 every call but `committed` -- and by a
 * statement's marks: stall (stuck from then on, that call never answered), late (answered after 700 ms, 999), drop (its
 * connection ended, and `committed` never answered after). ctl[CLOSES]: connections ended; ctl[PROBES]: the client's
 * worker's sessions asking whether it answers again. */
function fakeService(): void {
  const { parentPort, workerData } = process.getBuiltinModule("node:worker_threads");
  const net = process.getBuiltinModule("node:net");
  const { sock, ctl } = workerData as { sock: string; ctl: Int32Array };
  const [MODE, CLOSES, PROBES] = [0, 1, 2];
  const [STUCK, MUTE, NO_OUTCOME] = [1, 2, 3];
  let sessions = 0;
  const server = net.createServer((c) => {
    let buf = Buffer.alloc(0);
    const inTx = new Map<unknown, boolean>();
    c.on("close", () => Atomics.add(ctl, CLOSES, 1));
    c.on("error", () => undefined);
    const answer = (id: number, value: unknown): void => {
      const body = Buffer.from(JSON.stringify(value));
      if (c.destroyed) return;
      c.write(`${JSON.stringify({ id, bytes: body.length })}\n`);
      c.write(body);
    };
    const serve = (id: number, op: string, args: Record<string, unknown>): void => {
      const mode = Atomics.load(ctl, MODE);
      if (mode === MUTE) return;
      if (op === "hello") return answer(id, {});
      if (mode === STUCK) return;
      if (op === "open") {
        if (String(args.name).includes("asking whether")) Atomics.add(ctl, PROBES, 1);
        sessions += 1;
        return answer(id, { session: sessions, db: args.db, write: args.write });
      }
      if (op === "committed") {
        if (mode !== NO_OUTCOME) answer(id, { committed: false, rowcount: null, lastrowid: null, settling: false });
        return;
      }
      if (op !== "run") return answer(id, null);
      const sql = String(args.sql);
      if (sql.includes("/*stall*/")) return void Atomics.store(ctl, MODE, STUCK);
      if (sql.includes("/*drop*/")) {
        Atomics.store(ctl, MODE, NO_OUTCOME);
        return void c.destroy();
      }
      const kw = (/^\s*([A-Za-z]+)/.exec(sql)?.[1] ?? "").toUpperCase();
      if (kw === "BEGIN" || kw === "SAVEPOINT") inTx.set(args.session, true);
      if (["COMMIT", "END", "ROLLBACK", "RELEASE"].includes(kw)) inTx.set(args.session, false);
      const read = kw === "SELECT";
      const late = sql.includes("/*late*/");
      const ran = {
        columns: read ? ["n"] : null,
        rows: read ? [[late ? 999 : 1]] : [],
        cursor: null,
        rowcount: read ? -1 : 1,
        lastrowid: null,
        changes: 0,
        in_transaction: !!inTx.get(args.session),
      };
      if (late) setTimeout(() => answer(id, ran), 700);
      else answer(id, ran);
    };
    c.on("data", (d: Buffer) => {
      buf = Buffer.concat([buf, d]);
      for (;;) {
        const nl = buf.indexOf(10);
        if (nl < 0) return;
        const h = JSON.parse(buf.subarray(0, nl).toString()) as { id: number; op: string; bytes: number };
        if (buf.length < nl + 1 + h.bytes) return;
        const args = h.bytes ? JSON.parse(buf.subarray(nl + 1, nl + 1 + h.bytes).toString()) : {};
        buf = buf.subarray(nl + 1 + h.bytes);
        serve(h.id, h.op, args as Record<string, unknown>);
      }
    });
  });
  server.listen(sock, () => parentPort?.postMessage("listening"));
}

async function fake(mode = HEALTHY) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dbstuck-"));
  const sock = path.join(dir, "db.sock");
  const ctl = new Int32Array(new SharedArrayBuffer(4 * 4));
  Atomics.store(ctl, MODE, mode);
  const w = new Worker(`(${fakeService.toString()})()`, { eval: true, workerData: { sock, ctl } });
  w.unref(); // (a test failed before its stop keeps no process alive)
  await new Promise((res) => w.once("message", res));
  const file = path.join(dir, "lighthouse.db");
  return { sock, ctl, file, stop: () => w.terminate() };
}

/** `ok()` waited for (other threads at work meanwhile): how long it took. */
async function until(ok: () => boolean, ms: number, what: string): Promise<number> {
  const began = performance.now();
  while (!ok()) {
    if (performance.now() - began > ms) throw new Error(`not ${what} in ${ms} ms`);
    await new Promise((r) => setTimeout(r, 50));
  }
  return performance.now() - began;
}

const answering = (db: SyncDb) => () => {
  try {
    return db.prepare("SELECT 1 AS n").get()?.n === 1;
  } catch {
    return false;
  }
};

const STUCK_WORDS = /has not answered for \d+ s: it is stuck or overloaded/;
const NOT_KNOWN = /whether this change was saved is not known -- Lighthouse starts it again if it stays stuck/;

describe("db_client: a service that does not answer", () => {
  it("waits a session's lock wait and 7 s more (15 s as the store opens them), a `long` one's 120 s", () => {
    assert.equal(answerWait({}), 15_000);
    assert.equal(answerWait({ timeout: 8000 }), 15_000);
    assert.equal(answerWait({ timeout: 2000 }), 9000);
    assert.equal(answerWait({ timeout: 8000, long: "lighthouse.db's schema steps" }), LONG_WAIT_MS);
    assert.equal(LONG_WAIT_MS, 120_000);
  });

  it("is said stuck at its wait, every call after at once, and works again once it answers", async (t) => {
    const f = await fake();
    const db = new SyncDb(f.file, { socket: f.sock, wait: 400 });
    assert.equal(db.prepare("SELECT 1 AS n").get()?.n, 1);
    let began = performance.now();
    let said = "";
    assert.throws(
      () => db.prepare("SELECT /*stall*/ 1").get(),
      (e: unknown) => e instanceof DbDownError && STUCK_WORDS.test((said = e.message)),
    );
    const held = performance.now() - began;
    assert.ok(held >= 400 && held < 1400, `held ${held.toFixed(0)} ms`);
    assert.match(said, /-- Lighthouse starts it again if it stays stuck \(its watch, [^)]+\); try again in a moment$/);
    assert.doesNotMatch(said, /not known/); // (a read)
    const each: number[] = [];
    for (let i = 0; i < 50; i++) {
      began = performance.now();
      assert.throws(
        () => db.prepare("SELECT 1").get(),
        (e: unknown) => e instanceof DbDownError && STUCK_WORDS.test(e.message),
      );
      each.push(performance.now() - began);
    }
    each.sort((a, b) => a - b);
    t.diagnostic(`while stuck, a call's failure: p50 ${each[25].toFixed(3)} ms, max ${each[49].toFixed(3)} ms`);
    assert.ok(each[25] < 5 && each[49] < 50, `p50 ${each[25]} max ${each[49]} ms`);
    await until(() => Atomics.load(f.ctl, CLOSES) >= 1, 2000, "its connection dropped");
    Atomics.store(f.ctl, MODE, HEALTHY);
    const back = await until(answering(db), 5000, "answered again");
    t.diagnostic(`answered again ${back.toFixed(0)} ms after the service did`);
    assert.ok(Atomics.load(f.ctl, PROBES) >= 1);
    db.close();
    await f.stop();
  });

  it("never takes an answer come late for another call's", async () => {
    const f = await fake();
    const db = new SyncDb(f.file, { socket: f.sock, wait: 300 });
    assert.throws(() => db.prepare("SELECT /*late*/ 1 AS n").get(), DbDownError);
    await until(answering(db), 5000, "answered again");
    await new Promise((r) => setTimeout(r, 800)); // (the late answer's time passed)
    assert.equal(db.prepare("SELECT 1 AS n").get()?.n, 1);
    db.close();
    await f.stop();
  });

  it("inside a transaction: TransactionLostError, plainly, the transaction rolled back; at its COMMIT or a write alone, not known", async () => {
    const f = await fake();
    const db = new SyncDb(f.file, { socket: f.sock, wait: 400 });
    db.exec("BEGIN IMMEDIATE");
    assert.equal(db.isTransaction, true);
    let lost: unknown = null;
    assert.throws(
      () => db.prepare("UPDATE t /*stall*/ SET x = 1").run(),
      (e: unknown) => {
        lost = e;
        return (
          e instanceof TransactionLostError &&
          new RegExp(`${STUCK_WORDS.source}: this transaction was rolled back, nothing of it saved`).test(e.message)
        );
      },
    );
    assert.equal(db.isTransaction, false); // (so the store's `if (db.isTransaction) ROLLBACK` asks nothing)
    assert.equal(unavailable(lost), (lost as Error).message); // (the page told it plainly: 503)
    Atomics.store(f.ctl, MODE, HEALTHY);
    await until(answering(db), 5000, "answered again");
    db.exec("BEGIN IMMEDIATE");
    db.prepare("INSERT INTO t (x) VALUES (1)").run();
    assert.throws(
      () => db.exec("COMMIT /*stall*/"),
      (e: unknown) => e instanceof DbDownError && NOT_KNOWN.test(e.message),
    );
    assert.equal(db.isTransaction, false);
    Atomics.store(f.ctl, MODE, HEALTHY);
    await until(answering(db), 5000, "answered again");
    assert.throws(
      () => db.prepare("INSERT /*stall*/ INTO t (x) VALUES (2)").run(),
      (e: unknown) => e instanceof DbDownError && NOT_KNOWN.test(e.message),
    );
    db.close();
    await f.stop();
  });

  it("loses another session's transaction on the dropped connection, plainly, at its next statement", async () => {
    const f = await fake();
    const db = new SyncDb(f.file, { socket: f.sock, wait: 400 });
    const other = new SyncDb(f.file, { socket: f.sock, wait: 400 });
    other.exec("BEGIN IMMEDIATE");
    assert.throws(() => db.prepare("SELECT /*stall*/ 1").get(), DbDownError);
    assert.throws(
      () => other.prepare("INSERT INTO t (x) VALUES (1)").run(),
      (e: unknown) => e instanceof TransactionLostError && /nothing of it saved/.test(e.message),
    );
    assert.equal(other.isTransaction, false);
    Atomics.store(f.ctl, MODE, HEALTHY);
    await until(answering(other), 5000, "answered again"); // (the same SyncDb, a new session)
    other.close();
    db.close();
    await f.stop();
  });

  it("says a lost write not known to be saved where its outcome goes unanswered (never its own Lost)", async () => {
    const f = await fake();
    const db = new SyncDb(f.file, { socket: f.sock, wait: 400 });
    assert.throws(
      () => db.prepare("INSERT /*drop*/ INTO t (x) VALUES (1)").run(),
      (e: unknown) => e instanceof DbDownError && NOT_KNOWN.test(e.message),
    );
    db.close();
    await f.stop();
  });

  it("is said down where it takes a connection and never says hello", async () => {
    const f = await fake(MUTE);
    const began = performance.now();
    assert.throws(
      () => new SyncDb(f.file, { socket: f.sock, wait: 400 }),
      (e: unknown) => e instanceof DbDownError && /no answer to its hello/.test(e.message),
    );
    assert.ok(performance.now() - began < 3500, `held ${(performance.now() - began).toFixed(0)} ms`);
    await f.stop();
  });
});

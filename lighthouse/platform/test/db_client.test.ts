// The database service's synchronous client (src/connections/services/db_client.ts; DESIGN.md, step 38) against the real service
// (`python -m lighthouse.core.log.service`, which serves it beside the log's) on scratch homes: node:sqlite's shapes and
// errors, transactions, a write killed between its commit and its answer landing once, the service down and back
// (said plainly, never hung), its cost per call beside node:sqlite's, and the client as the platform's one bundled
// file would carry it. The service itself: tests/test_db_service.py.
import assert from "node:assert/strict";
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { after, describe, it } from "node:test";
import {
  DbDownError,
  RECONNECT_WAIT_MS,
  SqliteError,
  SyncDb,
  TransactionLostError,
  isScript,
  keyword,
  savepointName,
  socketFor,
} from "../src/connections/services/db_client.ts";
import { socketPath } from "../src/shared/home_folder.ts";

// (these tests start services of their own, each found by its home -- not one LIGHTHOUSE_DB_SOCKET names: the
// platform tests' own, test/db_service.ts's, or the Python suite's when tests/test_platform_ts.py runs them)
delete process.env.LIGHTHOUSE_DB_SOCKET;

const ROOT = path.resolve(import.meta.dirname, "..", "..", "..");

/** The Python the service runs on, found as the rest of the selection finds it (tests/selection/runners.py: the
 * worktree's own .venv, else the Python the selection runs on, which it names in LIGHTHOUSE_PYTHON): the first of
 * LIGHTHOUSE_TEST_PYTHON, LIGHTHOUSE_PYTHON, this checkout's .venv, python3.13, python3 of Lighthouse's version (3.11 or newer:
 * macOS's own python3 is 3.9) that imports this checkout's log service -- else null, and these tests are skipped saying why,
 * never failed for want of one. */
function lighthousePython(): string | null {
  const candidates = [
    process.env.LIGHTHOUSE_TEST_PYTHON,
    process.env.LIGHTHOUSE_PYTHON,
    path.join(ROOT, ".venv", "bin", "python"),
    "python3.13",
    "python3",
  ].filter((p): p is string => !!p);
  for (const py of candidates) {
    // (Lighthouse's version, pyproject's requires-python: an older one imports these, then fails as the service runs)
    const check =
      "import sys; assert sys.version_info >= (3, 11); import lighthouse.core.log.service, lighthouse.core.db.server";
    const ran = spawnSync(py, ["-c", check], {
      cwd: ROOT,
      env: { ...process.env, PYTHONPATH: ROOT },
      stdio: "ignore",
      timeout: 30_000,
    });
    if (ran.status === 0) return py;
  }
  return null;
}
const FOUND = lighthousePython();
const PYTHON = FOUND ?? "python3";
const NO_PYTHON = FOUND
  ? false
  : "no Python here runs Lighthouse's log service (LIGHTHOUSE_TEST_PYTHON, LIGHTHOUSE_PYTHON, .venv, python3.13, python3 tried)";

function env(extra: Record<string, string> = {}): NodeJS.ProcessEnv {
  const out: NodeJS.ProcessEnv = {};
  for (const [k, v] of Object.entries(process.env))
    if (!k.startsWith("LIGHTHOUSE_") && !k.startsWith("AG_") && k !== "PYTHONPATH") out[k] = v;
  return { ...out, PYTHONPATH: ROOT, ...extra };
}

const started: ChildProcess[] = [];
after(() => {
  for (const p of started) if (p.exitCode === null) p.kill("SIGTERM");
});

/** The home's log service, and with it the database service; `keep`: started again each time it ends (as the
 * supervisor does), by a keeper process -- so it comes back while the test's own thread is waiting in a call. */
function service(home: string, extra: Record<string, string> = {}, keep = false): ChildProcess {
  const cmd = ["-P", "-m", "lighthouse.core.log.service", "--home", home];
  const keeper = [
    "-c",
    "import subprocess, sys, signal, time\n" +
      "child = None\n" +
      "def stop(*_):\n    child and child.terminate(); sys.exit(0)\n" +
      "signal.signal(signal.SIGTERM, stop)\n" +
      "while True:\n    child = subprocess.Popen(sys.argv[1:]); child.wait(); time.sleep(0.2)\n",
    PYTHON,
    ...cmd,
  ];
  const p = spawn(PYTHON, keep ? keeper : cmd, { cwd: ROOT, env: env(extra), stdio: ["ignore", "ignore", "ignore"] });
  started.push(p);
  return p;
}

async function answers(sock: string, ms = 15_000): Promise<void> {
  const end = Date.now() + ms;
  for (;;) {
    const ok = await new Promise<boolean>((res) => {
      const s = net.createConnection(sock);
      s.on("connect", () => {
        s.destroy();
        res(true);
      });
      s.on("error", () => res(false));
    });
    if (ok) return;
    if (Date.now() > end) throw new Error(`no database service at ${sock}`);
    await new Promise((r) => setTimeout(r, 50));
  }
}

async function home(extra: Record<string, string> = {}, keep = false, at = os.tmpdir()) {
  const h = fs.mkdtempSync(path.join(at, "dbts-"));
  const p = service(h, extra, keep);
  const sock = socketPath(h, "db.sock");
  await answers(sock);
  return { home: h, proc: p, sock, file: path.join(h, "lighthouse.db") };
}

function stopped(p: ChildProcess): Promise<void> {
  return new Promise((res) => {
    if (p.exitCode !== null) return res();
    p.once("exit", () => res());
    p.kill("SIGTERM");
  });
}

describe("db_client: statements' words", () => {
  it("tells a statement's first word, a savepoint's name, and a script", () => {
    assert.equal(keyword("  -- a note\n /* more */ begin immediate"), "BEGIN");
    assert.equal(savepointName('RELEASE SAVEPOINT "Ab"'), "ab");
    assert.equal(isScript("BEGIN IMMEDIATE"), false);
    assert.equal(isScript("CREATE TABLE a (x);"), false);
    assert.equal(isScript("INSERT INTO a VALUES (';'); INSERT INTO a VALUES (2)"), true);
    assert.equal(isScript("SELECT 1; -- done"), false);
  });
});

describe("db_client: as node:sqlite", { skip: NO_PYTHON }, () => {
  it("answers as node:sqlite does: rows, blobs, named parameters, none, errors", async () => {
    const h = await home();
    const ours = new SyncDb(h.file);
    const theirs = new DatabaseSync(path.join(h.home, "plain.db"));
    for (const db of [ours, theirs]) {
      db.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, b BLOB, x REAL, s TEXT)");
      assert.deepEqual(db.prepare("INSERT INTO t (b, x, s) VALUES (?, ?, ?)").run(new Uint8Array([1, 2]), 1.5, "a"), {
        lastInsertRowid: 1,
        changes: 1,
      });
    }
    const pick = (db: SyncDb | DatabaseSync) => ({
      row: db.prepare("SELECT * FROM t").get(),
      all: db.prepare("SELECT id, s FROM t WHERE id >= ?").all(1),
      none: db.prepare("SELECT * FROM t WHERE id = 99").get(),
      named: db.prepare("SELECT $a + :b AS s").get({ a: 1, b: 2 }),
      updated: db.prepare("UPDATE t SET s = 'b' WHERE id = 1").run(),
    });
    assert.deepEqual(pick(ours), pick(theirs));
    assert.equal(Object.getPrototypeOf(ours.prepare("SELECT 1 AS one").get()), null);
    for (const [sql, words] of [
      ["SELECT * FROM nope", "no such table: nope"],
      ["INSERT INTO t (id) VALUES (1)", "UNIQUE constraint failed: t.id"],
    ]) {
      const got = (db: SyncDb | DatabaseSync) => {
        try {
          db.prepare(sql).run();
        } catch (e) {
          const err = e as { message: string; code: string; errcode: number };
          return { message: err.message, code: err.code, errcode: err.errcode };
        }
        return null;
      };
      assert.deepEqual(got(ours), got(theirs));
      assert.equal(got(ours)?.message, words);
    }
    ours.close();
    theirs.close();
    assert.equal(ours.isOpen, false);
    await stopped(h.proc);
  });

  it("keeps transactions as node:sqlite's isTransaction says, and runs a script", async () => {
    const h = await home();
    const db = new SyncDb(h.file);
    db.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, s TEXT); INSERT INTO t (s) VALUES ('script');");
    db.exec("BEGIN IMMEDIATE");
    assert.equal(db.isTransaction, true);
    db.prepare("INSERT INTO t (s) VALUES (?)").run("a");
    db.exec("ROLLBACK");
    assert.equal(db.isTransaction, false);
    db.exec("BEGIN IMMEDIATE");
    db.prepare("INSERT INTO t (s) VALUES (?)").run("b");
    db.exec("COMMIT");
    const ro = new SyncDb(h.file, { readOnly: true });
    assert.deepEqual(
      ro
        .prepare("SELECT s FROM t ORDER BY id")
        .all()
        .map((r) => r.s),
      ["script", "b"],
    );
    assert.throws(() => ro.prepare("INSERT INTO t (s) VALUES ('no')").run(), SqliteError);
    db.close();
    ro.close();
    await stopped(h.proc);
  });
});

describe("db_client: where the service is", { skip: NO_PYTHON }, () => {
  it("finds it where the log service serves it, in the temporary folder for a home too long for run/db.sock", async () => {
    // (a home whose run/db.sock's real path is 104 bytes or more: a socket's path is at most 103 on macOS)
    const deep = fs.mkdtempSync(path.join(os.tmpdir(), "dbts-long-"));
    const at = path.join(deep, "x".repeat(Math.max(1, 110 - Buffer.byteLength(fs.realpathSync(deep)))));
    fs.mkdirSync(at);
    const h = await home({}, false, at);
    assert.ok(Buffer.byteLength(path.join(fs.realpathSync(h.home), "run", "db.sock")) >= 104);
    assert.notEqual(h.sock, path.join(h.home, "run", "db.sock")); // (its temporary folder's file)
    assert.equal(socketFor(h.file, undefined, {}), h.sock);
    assert.equal(socketFor(path.join(h.home, "agents", "context.db"), undefined, {}), h.sock);
    const db = new SyncDb(h.file); // (no socket named: found as the platform's store finds it)
    db.exec("CREATE TABLE t (x)");
    db.prepare("INSERT INTO t (x) VALUES (?)").run(1);
    assert.equal(db.prepare("SELECT x FROM t").get()?.x, 1);
    db.close();
    await stopped(h.proc);
    const short = fs.mkdtempSync(path.join(os.tmpdir(), "dbts-"));
    assert.equal(socketFor(path.join(short, "lighthouse.db"), undefined, {}), path.join(short, "run", "db.sock"));
  });
});

describe("db_client: the service killed, down, and back", { skip: NO_PYTHON }, () => {
  it("lands a write killed between its commit and its answer once", async () => {
    const mark = path.join(os.tmpdir(), `db-exit-${process.pid}-${Date.now()}`);
    const h = await home({ LIGHTHOUSE_DB_TEST_EXIT: "after_commit", LIGHTHOUSE_DB_TEST_EXIT_MARK: mark }, true);
    const db = new SyncDb(h.file);
    db.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, s TEXT)");
    fs.writeFileSync(mark, "");
    const got = db.prepare("INSERT INTO t (s) VALUES ('once')").run();
    assert.deepEqual(got, { changes: 1, lastInsertRowid: 1 });
    assert.equal(fs.existsSync(mark), false); // (the service did die at its commit)
    fs.writeFileSync(mark, "");
    db.exec("BEGIN IMMEDIATE");
    db.prepare("INSERT INTO t (s) VALUES ('tx')").run();
    db.exec("COMMIT"); // (its answer lost: the service says it was committed)
    assert.equal(db.isTransaction, false);
    const plain = new DatabaseSync(h.file, { readOnly: true });
    assert.deepEqual(
      plain
        .prepare("SELECT s, count(*) AS n FROM t GROUP BY s ORDER BY s")
        .all()
        .map((r) => [r.s, r.n]),
      [
        ["once", 1],
        ["tx", 1],
      ],
    );
    plain.close();
    db.close();
    await stopped(h.proc);
  });

  it("is lost, never applied, when killed inside a transaction before its commit", async () => {
    const mark = path.join(os.tmpdir(), `db-exit-b-${process.pid}-${Date.now()}`);
    const h = await home({ LIGHTHOUSE_DB_TEST_EXIT: "before_commit", LIGHTHOUSE_DB_TEST_EXIT_MARK: mark }, true);
    const db = new SyncDb(h.file);
    db.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, s TEXT)");
    db.exec("BEGIN IMMEDIATE");
    db.prepare("INSERT INTO t (s) VALUES ('tx')").run();
    fs.writeFileSync(mark, "");
    assert.throws(() => db.exec("COMMIT"), TransactionLostError);
    assert.equal(db.isTransaction, false);
    assert.equal(db.prepare("SELECT count(*) AS n FROM t").get()?.n, 0);
    db.close();
    await stopped(h.proc);
  });

  it("says plainly the service is down, at once, and works again once it is back", async () => {
    const h = await home();
    const db = new SyncDb(h.file);
    db.exec("CREATE TABLE t (x)");
    await stopped(h.proc);
    let began = Date.now();
    assert.throws(
      () => db.prepare("SELECT count(*) AS n FROM t").get(),
      (e: unknown) =>
        e instanceof DbDownError && /does not answer .* it is not running, or is starting again/.test(e.message),
    );
    assert.ok(Date.now() - began < RECONNECT_WAIT_MS + 1000, `held ${Date.now() - began} ms`);
    began = Date.now();
    assert.throws(() => db.prepare("SELECT 1").get(), DbDownError); // (just found down: tried once, said at once)
    assert.ok(Date.now() - began < 200, `held ${Date.now() - began} ms`);
    const again = service(h.home);
    await answers(h.sock);
    assert.equal(db.prepare("SELECT count(*) AS n FROM t").get()?.n, 0); // (the same SyncDb, a new session)
    db.prepare("INSERT INTO t (x) VALUES (1)").run();
    db.close();
    await stopped(again);
  });
});

/** A plain local round trip, timed `n` times as the client's calls are made -- a worker holding a Unix socket to a
 * Python process (an echo), the calling thread waiting on Atomics -- the least a call through the service can cost on
 * this machine now: what its cost is measured against, a loaded machine slowing both alike. -> each one's ms. */
async function plainRoundTrips(n: number): Promise<number[]> {
  const { Worker } = await import("node:worker_threads");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dbts-echo-"));
  const sock = path.join(dir, "e.sock");
  const echo = spawn(
    PYTHON,
    [
      "-c",
      // (each connection in turn: `answers`' own first, then the worker's)
      "import socket, sys\ns = socket.socket(socket.AF_UNIX)\ns.bind(sys.argv[1])\ns.listen(4)\nwhile True:\n" +
        "    c, _ = s.accept()\n    while True:\n        d = c.recv(65536)\n        if not d:\n            break\n" +
        "        c.sendall(d)\n    c.close()\n",
      sock,
    ],
    { stdio: "ignore" },
  );
  try {
    await answers(sock);
    const flag = new Int32Array(new SharedArrayBuffer(8)); // [0] calls asked (-1: the end), [1] calls answered
    const worker = new Worker(
      `const { workerData: { sock, flag } } = require("node:worker_threads");
       const c = require("node:net").createConnection(sock);
       let asked = 0;
       c.on("data", () => { Atomics.store(flag, 1, asked); Atomics.notify(flag, 1); });
       (async () => { for (;;) { await Atomics.waitAsync(flag, 0, asked).value; const k = Atomics.load(flag, 0);
         if (k < 0) { c.end(); return; } if (k !== asked) { asked = k; c.write("x"); } } })();`,
      { eval: true, workerData: { sock, flag } },
    );
    const each: number[] = [];
    for (let k = 1; k <= n + 200; k++) {
      const t0 = process.hrtime.bigint();
      Atomics.store(flag, 0, k);
      Atomics.notify(flag, 0);
      while (Atomics.load(flag, 1) !== k) Atomics.wait(flag, 1, k - 1, 10_000);
      if (k > 200) each.push(Number(process.hrtime.bigint() - t0) / 1e6); // (the first 200 warming it)
    }
    Atomics.store(flag, 0, -1);
    Atomics.notify(flag, 0);
    await worker.terminate();
    return each;
  } finally {
    echo.kill();
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

describe("db_client: its cost, and the bundle", { skip: NO_PYTHON }, () => {
  it("costs a local round trip a call (measured beside node:sqlite's)", async (t) => {
    const h = await home();
    const ours = new SyncDb(h.file);
    ours.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, s TEXT)");
    for (let i = 0; i < 100; i++) ours.prepare("INSERT INTO t (s) VALUES (?)").run(`row ${i}`);
    const theirs = new DatabaseSync(h.file, { readOnly: true });
    const spread = (each: number[]) => {
      each.sort((a, b) => a - b);
      const n = each.length;
      return { p50: each[Math.floor(n * 0.5)], p95: each[Math.floor(n * 0.95)], max: each[n - 1] };
    };
    const time = (db: SyncDb | DatabaseSync, n: number) => {
      const each: number[] = [];
      for (let i = 0; i < n; i++) {
        const t0 = process.hrtime.bigint();
        db.prepare("SELECT * FROM t WHERE id = ?").get((i % 100) + 1);
        each.push(Number(process.hrtime.bigint() - t0) / 1e6);
      }
      return spread(each);
    };
    time(ours, 200); // (warmed)
    const a = time(ours, 2000);
    const b = time(theirs, 2000);
    const plain = spread(await plainRoundTrips(2000)); // (the same moment's machine: its load slowing both alike)
    t.diagnostic(
      `per call, ms -- through the service: p50 ${a.p50.toFixed(3)} p95 ${a.p95.toFixed(3)} max ${a.max.toFixed(1)}; ` +
        `a plain round trip: p50 ${plain.p50.toFixed(3)} p95 ${plain.p95.toFixed(3)}; ` +
        `node:sqlite: p50 ${b.p50.toFixed(3)} p95 ${b.p95.toFixed(3)}; load ${os.loadavg()[0].toFixed(1)}`,
    );
    // about a plain round trip -- not a fixed 5 ms, missed at load ~60 by the machine, not by the client -- a call
    // that takes two, or waits on a poll, well past it. The median says it: a client that waits on a poll waits on
    // most calls. The tail, generous (8 ms past four plain round trips' p95): a loaded machine's spikes land on the
    // two series at different moments (p95 2.98 ms against a plain 0.29 at load 11, 2026-12-10), the client's never.
    // The slack, 3 ms on the median and 8 on the tail (2026-12-18; 1 and 5 before): CI's frontend job, its packages'
    // tests run at once (load 7-16), slows the service's median to 1-2 ms while the plain one, timed a moment after,
    // stays ~0.05 -- over 35 runs the median 0.3-0.5 ms when quiet, 2.0 at most (load 15.8), the tail 6.9 at most; the
    // 1 ms failed runs more than once. A client waiting on a poll (its retry's 50 ms) is still well past both.
    const said = `through the service p50 ${a.p50} p95 ${a.p95}; plain p50 ${plain.p50} p95 ${plain.p95} (ms)`;
    assert.ok(a.p50 < 4 * plain.p50 + 3, said);
    assert.ok(a.p95 < 4 * plain.p95 + 8, said);
    ours.close();
    theirs.close();
    await stopped(h.proc);
  });

  it("works bundled, as the platform's one file would carry it", async () => {
    const { rolldown } = await import("rolldown");
    const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "dbts-bundle-")), "db_client.mjs");
    const bundle = await rolldown({
      input: path.join(import.meta.dirname, "..", "src", "connections", "services", "db_client.ts"),
      platform: "node",
      logLevel: "silent",
    });
    const { output } = await bundle.generate({ format: "esm" });
    await bundle.close();
    fs.writeFileSync(out, output[0].code);
    const mod = (await import(out)) as typeof import("../src/connections/services/db_client.ts");
    const h = await home();
    const db = new mod.SyncDb(h.file);
    db.exec("CREATE TABLE t (x)");
    db.prepare("INSERT INTO t (x) VALUES (?)").run(42);
    assert.equal(db.prepare("SELECT x FROM t").get()?.x, 42);
    db.close();
    await stopped(h.proc);
  });
});

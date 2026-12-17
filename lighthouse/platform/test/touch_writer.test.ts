// The reader's touches kept off the platform's thread (relationships/marks/touch_writer.ts, touched.ts's `touchLater`):
// accepted at once whatever the database does, counted as touched from then, written in order with the moment each was
// made; what was not written made again, what may have been looked for first; one forgotten never brought back.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { describe, it } from "node:test";
import type { SyncDb } from "../src/connections/services/db_client.ts";
import { Store } from "../src/shared/store.ts";
import { SCHEMA, Touched } from "../src/relationships/marks/touched.ts";
import { type Done, type Job, LaterTouches, laterTouches, write } from "../src/relationships/marks/touch_writer.ts";
import { open as served } from "./db_service.ts";

/** A Run whose writes wait to be answered by the test: `jobs` as asked, `answer(done)` the oldest unanswered. */
function held() {
  const jobs: Job[] = [];
  const tells: ((d: Done) => void)[] = [];
  const run = (job: Job) =>
    new Promise<Done>((tell) => {
      jobs.push(job);
      tells.push(tell);
    });
  const answer = async (done: Done) => {
    tells.shift()!(done);
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
  };
  return { jobs, run, answer, waiting: () => tells.length };
}
const tick = (ms: number) => new Promise((r) => setTimeout(r, ms));
const brief = (j: Job) => [j.kind, j.group, j.item, j.at, j.check];

describe("touches kept later", () => {
  it("accepts at once while a write is not answered, one at a time, in the order made, each with its own moment", async () => {
    const h = held();
    const q = new LaterTouches(h.run);
    assert.equal(q.add("g", "a1", "T1"), true);
    assert.equal(q.add("g", "a2", "T2"), true);
    assert.equal(q.add("g", "a1", "T3"), true); // (touched again: its first moment stands)
    assert.deepEqual(q.overlay(), [
      { group: "g", item: "a1" },
      { group: "g", item: "a2" },
    ]);
    assert.deepEqual(h.jobs.map(brief), [["touch", "g", "a1", "T1", false]]); // one write, the rest behind it
    await h.answer({ ok: true });
    assert.deepEqual(h.jobs.map(brief).slice(1), [["touch", "g", "a2", "T2", false]]);
    assert.deepEqual(q.overlay(), [{ group: "g", item: "a2" }]);
    await h.answer({ ok: true });
    assert.deepEqual([q.overlay(), q.size, h.jobs.length], [[], 0, 2]);
  });

  it("makes a write that did not happen again later, the same; one that may have happened is looked for first", async () => {
    const h = held();
    const said: string[] = [];
    const q = new LaterTouches(h.run, (l) => said.push(l), { retryMs: 30 });
    q.add("g", "a1", "T1");
    q.add("g", "a2", "T2");
    await h.answer({ ok: false, uncertain: false, error: "the service is away" });
    assert.equal(h.jobs.length, 1); // not at once, and a2 not ahead of it
    assert.equal(q.overlay().length, 2); // still counted as touched
    await tick(60);
    assert.deepEqual(brief(h.jobs[1]), ["touch", "g", "a1", "T1", false]);
    await h.answer({ ok: false, uncertain: true, error: "no answer to its COMMIT" });
    assert.match(said[1], /whether it was saved is not known/);
    await tick(60);
    assert.deepEqual(brief(h.jobs[2]), ["touch", "g", "a1", "T1", true]); // read first, then written only if absent
    await h.answer({ ok: true });
    assert.deepEqual(brief(h.jobs[3]), ["touch", "g", "a2", "T2", false]);
    await h.answer({ ok: true });
    assert.equal(q.size, 0);
  });

  it("a Run that throws is a write whose outcome is not known", async () => {
    const jobs: Job[] = [];
    const q = new LaterTouches(
      async (job) => {
        jobs.push(job);
        if (jobs.length === 1) throw new Error("its writer ended");
        return { ok: true };
      },
      () => {},
      { retryMs: 20 },
    );
    q.add("g", "a1", "T1");
    await tick(80);
    assert.deepEqual(jobs.map(brief), [
      ["touch", "g", "a1", "T1", false],
      ["touch", "g", "a1", "T1", true],
    ]);
  });

  it("never brings back a mark its item has lost: pending dropped, one being written taken out by its moment", async () => {
    const h = held();
    const q = new LaterTouches(h.run);
    q.add("g", "a1", "T1"); // being written
    q.add("g", "a2", "T2"); // pending
    q.add("h", "a2", "T2");
    q.forget(["a1", "a2"]);
    assert.deepEqual(q.overlay(), []);
    await h.answer({ ok: true }); // a1's write lands after it was forgotten
    assert.deepEqual(h.jobs.map(brief).slice(1), [["untouch", "", "a1", "T1", true]]); // (a2 never written)
    await h.answer({ ok: true });
    assert.deepEqual([q.size, h.jobs.length], [0, 2]);
    // forgotten while written, then touched again: the old moment undone, the new touch written after
    q.add("g", "a3", "T5");
    q.forget(["a3"]);
    q.add("g", "a3", "T9");
    assert.deepEqual(q.overlay(), [{ group: "g", item: "a3" }]);
    await h.answer({ ok: false, uncertain: true, error: "no answer" }); // (T5 may be there)
    const after = h.jobs.slice(3).map(brief);
    assert.deepEqual(after[0], ["untouch", "", "a3", "T5", true]);
    await h.answer({ ok: true });
    assert.deepEqual(brief(h.jobs.at(-1)!), ["touch", "g", "a3", "T9", true]);
    await h.answer({ ok: true });
    assert.equal(h.jobs.length, 5);
    assert.equal(q.size, 0);
  });

  it("holds no more than its bound, and says so rather than wait", () => {
    const h = held();
    const q = new LaterTouches(h.run, () => {}, { max: 2 });
    assert.deepEqual(
      [q.add("g", "a1", "T"), q.add("g", "a2", "T"), q.add("g", "a3", "T"), q.add("g", "a1", "U")],
      [true, true, false, true],
    );
    assert.equal(q.overlay().length, 2);
  });
});

describe("a touch's write", () => {
  const file = () => path.join(fs.mkdtempSync(path.join(os.tmpdir(), "gx-touch-")), "lighthouse.db");
  const open = (f: string) => new DatabaseSync(f) as unknown as SyncDb;
  const rows = (f: string) =>
    (
      new DatabaseSync(f).prepare("SELECT group_name, item, at FROM touched ORDER BY item, group_name").all() as Row[]
    ).map((r) => [r.group_name, r.item, r.at]);
  type Row = Record<string, unknown>;
  const job = (o: Partial<Job>): Job => ({
    id: 1,
    kind: "touch",
    group: "g",
    item: "a1",
    at: "T1",
    check: false,
    ...o,
  });

  it("keeps the first moment, reads first where asked, and takes out only the moment it is given", () => {
    const f = file();
    assert.deepEqual(write(f, SCHEMA, job({}), open), { ok: true });
    assert.deepEqual(write(f, SCHEMA, job({ at: "T2" }), open), { ok: true }); // (a later touch: the first stands)
    assert.deepEqual(write(f, SCHEMA, job({ at: "T3", check: true }), open), { ok: true });
    assert.deepEqual(rows(f), [["g", "a1", "T1"]]);
    assert.deepEqual(write(f, SCHEMA, job({ kind: "untouch", at: "T9" }), open), { ok: true }); // not its moment
    assert.deepEqual(rows(f), [["g", "a1", "T1"]]);
    assert.deepEqual(write(f, SCHEMA, job({ kind: "untouch", at: "T1" }), open), { ok: true });
    assert.deepEqual(rows(f), []);
  });

  it("says nothing was kept unless the COMMIT itself went unanswered", () => {
    const f = file();
    write(f, SCHEMA, job({ item: "seed" }), open);
    const failing = (at: string) => (file_: string) => {
      if (at === "open") throw new Error("down at open");
      const db = new DatabaseSync(file_);
      return {
        prepare: (sql: string) => {
          if (at === "write") throw new Error("down at write");
          return db.prepare(sql);
        },
        exec: (sql: string) => {
          if (at === "begin" && sql.startsWith("BEGIN")) throw new Error("down at begin");
          if (at === "commit" && sql === "COMMIT") throw new Error("no answer to COMMIT");
          db.exec(sql);
        },
        get isTransaction() {
          return db.isTransaction;
        },
        close: () => db.close(),
      } as unknown as SyncDb;
    };
    for (const at of ["open", "begin", "write"]) {
      const done = write(f, SCHEMA, job({}), failing(at));
      assert.deepEqual([done.ok, done.ok ? null : done.uncertain], [false, false], at);
    }
    const done = write(f, SCHEMA, job({}), failing("commit"));
    assert.deepEqual([done.ok, done.ok ? null : done.uncertain], [false, true]);
    assert.deepEqual(rows(f), [["g", "seed", "T1"]]); // (rolled back here: its session closed)
  });
});

describe("Touched with a writer", () => {
  it("counts a touch from the moment it is accepted, in its group, and forgets it before it is written", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-touched-"));
    const store = new Store(path.join(dir, "lighthouse.db"), (f, o) => new DatabaseSync(f, { readOnly: o.readOnly }));
    const t = new Touched(store);
    assert.equal(t.touchLater("g", ["a0"]), 0); // (no writer given: written now, as `touch`)
    assert.deepEqual([...t.items()], ["a0"]);
    const h = held();
    t.later = new LaterTouches(h.run);
    assert.equal(t.touchLater("g", ["a1", "a1", "", "folder:3"]), 0);
    assert.equal(t.touchLater("", ["a2"]), 0);
    assert.deepEqual([...t.items()].sort(), ["a0", "a1", "a2", "folder:3"]);
    assert.deepEqual(t.actors("g"), ["a0", "a1", "a2"]); // (one of no known group among them; no folder)
    assert.deepEqual(t.actors("other"), ["a2"]);
    t.forget(["a1"]);
    assert.deepEqual(t.actors("g"), ["a0", "a2"]);
    assert.equal(h.jobs.length, 1); // nothing waited for: one write asked, unanswered throughout
  });
});

describe("the writer's thread", () => {
  it("runs main.ts's file, which gives it the database service's sessions: a touch accepted is written there", async () => {
    const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "gx-touch-thread-")), "lighthouse.db");
    const said: string[] = [];
    const touches = laterTouches(path.resolve(import.meta.dirname, "../src/main.ts"), f, (l) => void said.push(l));
    assert.equal(touches.add("g", "a1", "T1"), true);
    for (const end = Date.now() + 60_000; touches.size && Date.now() < end;)
      await new Promise((r) => setTimeout(r, 50));
    assert.equal(touches.size, 0, said.join("\n"));
    const db = served(f, { readOnly: true });
    try {
      const rows = db.prepare("SELECT group_name, item, at FROM touched").all();
      assert.deepEqual(
        rows.map((r) => ({ ...r })),
        [{ group_name: "g", item: "a1", at: "T1" }],
      );
    } finally {
      db.close();
    }
  });
});

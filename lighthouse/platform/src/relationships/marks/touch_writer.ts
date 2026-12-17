// The reader's touches kept LATER (marks/touched.ts's `touchLater`): accepted on the platform's thread with the moment
// they were made, written to lighthouse.db off it. The store's sessions are synchronous (connections/services/
// db_client.ts: the platform's one thread waits on each answer), and on a copy of the home's data a write is the
// server's: with its link silent, a touch written inline held every request of the page for the client's whole wait
// (15 s, measured) after a send the agent layer had already taken. So a thread of its own makes the write -- the same
// client, blocking that thread alone -- and the platform's goes on.
//
//   LaterTouches    what was accepted and is not known written yet, in the order accepted, one (group, item) once (its
//                   first moment kept: the table's own rule, INSERT OR IGNORE). At most MAX of them; one more is
//                   refused (said by its caller), never waited for.
//     add           accepted now: counted as touched from this moment (`overlay`: Touched's reads say it), written
//                   when the writer comes to it
//     forget        the items' pending touches dropped (Touched.forget: an actor discarded, a folder gone) -- and one
//                   being written at that moment is taken out again once its write ends, by the moment it carried, so
//                   a write that completes late never brings back a mark its item has lost
//     overlay       what is accepted and not forgotten
//   One write at a time, in order. A write that did not happen (the service away, refused, the worker gone before it
//   began) is made again RETRY_MS later -- it is the same touch at the same moment. One whose outcome is NOT KNOWN (no
//   answer to its COMMIT) is never sent again as it was: the next write of it first reads, in the server's own
//   session, whether the row is there, and inserts only where it is not.
//   Nothing waits at the platform's end: what is pending then is not kept (as a touch that failed was not), said.
//
//   workerRun(script, file)  the Run that makes each write on a worker thread running `script`: main.ts's own file
//                    (the platform's one bundle, or main.ts itself), whose entry point gives that thread its sessions
//                    (`serveWrites`: db_client.ts's, a part this one does not import) -- started at the first write,
//                    never keeping the process alive.
import { isMainThread, parentPort, Worker, workerData } from "node:worker_threads";
import type { SqlDb } from "../../shared/store.ts";
import { SCHEMA } from "./touched.ts";

export const ROLE = "lighthouse-touch-writer";
export const RETRY_MS = 5000;
export const MAX = 1000;

export interface Job {
  id: number;
  kind: "touch" | "untouch";
  group: string;
  item: string;
  at: string;
  /** read first whether it is there: after a write of it whose outcome was not known */
  check: boolean;
}
export type Done = { ok: true } | { ok: false; uncertain: boolean; error: string };
export type Run = (job: Job) => Promise<Done>;

interface Entry {
  group: string;
  item: string;
  at: string;
  check: boolean;
  writing: boolean;
  forgotten: boolean;
}

const keyOf = (group: string, item: string): string => `${group}\u0000${item}`;

export class LaterTouches {
  private readonly pending = new Map<string, Entry>();
  private readonly undo: { item: string; at: string }[] = [];
  private busy = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private next = 1;
  private readonly run: Run;
  private readonly say: (line: string) => void;
  private readonly retryMs: number;
  private readonly max: number;

  constructor(run: Run, say: (line: string) => void = () => {}, o: { retryMs?: number; max?: number } = {}) {
    this.run = run;
    this.say = say;
    this.retryMs = o.retryMs ?? RETRY_MS;
    this.max = o.max ?? MAX;
  }

  /** `item` touched in `group` at `at`, accepted -> false where no more can be held (nothing accepted). */
  add(group: string, item: string, at: string): boolean {
    const key = keyOf(group, item);
    const was = this.pending.get(key);
    if (was && !was.forgotten) return true; // (its first moment stands, as the table keeps it)
    if (!was && this.pending.size >= this.max) return false;
    if (was) {
      // (forgotten while being written, touched again since: a new touch, written once the one under way has ended
      // and been taken out again -- by the writer's answer, which sees its moment is no longer this one's)
      was.forgotten = false;
      was.at = at;
      was.check = true;
      return true;
    }
    this.pending.set(key, { group, item, at, check: false, writing: false, forgotten: false });
    this.pump();
    return true;
  }

  /** The items' pending touches dropped, whatever their group. */
  forget(items: Iterable<string>): void {
    const gone = new Set(items);
    for (const [key, e] of this.pending) {
      if (!gone.has(e.item)) continue;
      if (e.writing) e.forgotten = true;
      else this.pending.delete(key);
    }
  }

  /** What is accepted and not written yet, as (group, item). */
  overlay(): { group: string; item: string }[] {
    return [...this.pending.values()].filter((e) => !e.forgotten).map((e) => ({ group: e.group, item: e.item }));
  }

  /** How many are not known written. */
  get size(): number {
    return this.pending.size + this.undo.length;
  }

  private later(): void {
    if (this.timer) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      this.pump();
    }, this.retryMs);
    this.timer.unref?.();
  }

  private pump(): void {
    if (this.busy || this.timer) return;
    const undo = this.undo[0];
    const entry = undo ? undefined : [...this.pending.values()].find((e) => !e.forgotten);
    if (!undo && !entry) return;
    this.busy = true;
    const job: Job = undo
      ? { id: this.next++, kind: "untouch", group: "", item: undo.item, at: undo.at, check: true }
      : { id: this.next++, kind: "touch", group: entry!.group, item: entry!.item, at: entry!.at, check: entry!.check };
    const at = job.at;
    if (entry) entry.writing = true;
    void this.run(job)
      .catch((err: unknown): Done => ({ ok: false, uncertain: true, error: String((err as Error)?.message ?? err) }))
      .then((done) => {
        this.busy = false;
        if (undo) {
          if (done.ok) this.undo.shift();
          else this.later();
        } else if (entry) {
          entry.writing = false;
          const key = keyOf(entry.group, entry.item);
          const mine = this.pending.get(key) === entry;
          const landed = done.ok || done.uncertain; // (it may be there)
          if (entry.forgotten || entry.at !== at) {
            // forgotten while it was written (and perhaps touched again): what this write may have put there goes
            if (landed) this.undo.push({ item: entry.item, at });
            if (entry.forgotten && mine) this.pending.delete(key);
          } else if (done.ok) {
            if (mine) this.pending.delete(key);
          } else {
            if (done.uncertain) entry.check = true;
            this.say(
              `platform: the reader's touch of ${entry.item} not kept yet (${done.error}): ` +
                (done.uncertain
                  ? "whether it was saved is not known -- looked for before it is written again"
                  : "written again later"),
            );
            this.later();
          }
        }
        if (!this.timer) this.pump();
      });
  }
}

// ------------------------------------------------------------------------------------------------ the write

/** One job's write, in a transaction of the service's own: where it failed says whether anything can have been kept
 * (only an unanswered COMMIT can). */
export function write(file: string, schema: string, job: Job, open: (file: string) => SqlDb): Done {
  let stage = "open";
  let db: SqlDb | undefined;
  try {
    db = open(file);
    stage = "begin";
    db.exec("BEGIN IMMEDIATE");
    stage = "write";
    db.exec(schema);
    if (job.kind === "untouch") {
      db.prepare("DELETE FROM touched WHERE item = ? AND at = ?").run(job.item, job.at);
    } else {
      const there =
        job.check && db.prepare("SELECT 1 FROM touched WHERE group_name = ? AND item = ?").get(job.group, job.item);
      if (!there)
        db.prepare("INSERT OR IGNORE INTO touched (group_name, item, at) VALUES (?, ?, ?)").run(
          job.group,
          job.item,
          job.at,
        );
    }
    stage = "commit";
    db.exec("COMMIT");
    stage = "done";
    return { ok: true };
  } catch (err) {
    return { ok: false, uncertain: stage === "commit", error: String((err as Error)?.message ?? err) };
  } finally {
    try {
      if (db && stage !== "done" && stage !== "commit" && db.isTransaction) db.exec("ROLLBACK");
    } catch {
      // (the session's end rolls it back)
    }
    try {
      db?.close();
    } catch {
      // (closed with its connection)
    }
  }
}

/** The Run that writes on a worker thread (the file's doc). A worker that ends with a write under way: that write's
 * outcome is not known; the next write starts another. */
export function workerRun(script: string, file: string, schema: string): Run {
  let worker: Worker | null = null;
  const waiting = new Map<number, (done: Done) => void>();
  const lost = (why: string) => {
    worker = null;
    for (const [, tell] of waiting) tell({ ok: false, uncertain: true, error: why });
    waiting.clear();
  };
  return (job) =>
    new Promise<Done>((tell) => {
      try {
        if (!worker) {
          const w = new Worker(script, { workerData: { role: ROLE, file, schema } });
          w.on("message", (m: { id: number; done: Done }) => {
            const told = waiting.get(m.id);
            waiting.delete(m.id);
            told?.(m.done);
          });
          w.on("error", (err) => worker === w && lost(`its writer ended: ${err.message}`));
          w.on("exit", () => worker === w && lost("its writer ended"));
          w.unref(); // (after its listeners: one for "message" refs its port again)
          worker = w;
        }
        waiting.set(job.id, tell);
        worker.postMessage(job);
      } catch (err) {
        waiting.delete(job.id);
        tell({ ok: false, uncertain: false, error: String((err as Error)?.message ?? err) });
      }
    });
}

/** The reader's touches of the home's `database`, kept on a thread of their own (main.ts's file, `script`): how many
 * were not kept is said if the platform ends before they are. */
export function laterTouches(script: string, database: string, say: (line: string) => void): LaterTouches {
  const touches = new LaterTouches(workerRun(script, database, SCHEMA), say);
  process.once("exit", () => {
    if (touches.size) say(`platform: ${touches.size} of the reader's touches were not kept before it ended`);
  });
  return touches;
}

/** Whether this thread is the writer's (the platform's bundle is one file: its entry point must not start a platform
 * in it -- main.ts). */
export const isWriter = (): boolean => !isMainThread && (workerData as { role?: string } | null)?.role === ROLE;

/** On the writer's thread, its writes made, each in a session `open` gives (main.ts's entry point: db_client.ts's). */
export function serveWrites(open: (file: string) => SqlDb): void {
  if (!isWriter()) return;
  const { file, schema } = workerData as { file: string; schema: string };
  parentPort!.on("message", (job: Job) =>
    parentPort!.postMessage({ id: job.id, done: write(file, schema, job, open) }),
  );
}

// The host's writes, in order (application_layer/server/app_host.py's `_write`, `_writing`, `_write_run`, `_hold`,
// `flush`; events_log.py, core's log/writes.py): an app's events and the host's records of its instances, once the host
// has checked the app may write them, go to the home's log service -- the types declared first, once a database for
// each, an event's own type and properties declared on the way (the service's `add_types`).
//
// The writes, in order -- those queued together written together: each run of one group's in one insert (up to
// WRITES_TOGETHER), and a read waits for every write queued before it (`flush`). A group with no database yet (a new
// one, before its first agent's first call: NO_DATABASE) holds its writes -- the later ones behind the first, in order,
// HELD_MAX at most, the oldest dropped past it -- and they are tried again every HELD_RETRY seconds once its database
// is there, never holding up another group's writes, nor a flush; so does a write the log service could not be reached
// for (LOG_DOWN). Another failure: each write of the run written alone, so one bad write loses only itself (said in
// the platform's log). Each write is to the group its group runs under (an actor on its own's: as the group it left --
// AgentAPI's `runs_under`). Written: `written(group, events)` told.
import fs from "node:fs";
import type { EventType } from "../interfaces/apps.ts";

export const HELD_RETRY = 2; // seconds between tries of a group's held writes
export const HELD_MAX = 1000; // the most writes held for one group: the oldest dropped past it
export const WRITES_TOGETHER = 50; // the most writes queued together written in one insert
export const NO_DATABASE = "no database for gatherer";
export const LOG_DOWN = "the log service does not answer";

export interface Write {
  group: string;
  properties: Record<string, unknown>;
  events: Record<string, unknown>[];
  types: EventType[];
}

/** The log service's calls (connections/services/'s LogCalls) and AgentAPI's `runs_under`, as the writer makes them. */
export interface WriteTo {
  /** the log's database: <home>/log.db, every group's */
  db: string;
  log(op: string, args: Record<string, unknown>): Promise<unknown>;
  runsUnder(group: string): Promise<string>;
  say(line: string): void;
}

/** An error of the log service's: refused in its own words, or down (not reached, gone, timed out). */
function down(err: unknown): boolean {
  const kind = (err as { kind?: string })?.kind;
  return !kind || ["lost", "timeout", "mismatch", "gone", "error"].includes(kind);
}

/** core's log/writes.py's Writes over the log service: the types declared first (once a database), then the events. */
export class EventsLog {
  private to: WriteTo;
  private declared = new Set<string>();

  constructor(to: WriteTo) {
    this.to = to;
  }

  /** Whether the home has its log (every group's): its log.db. */
  oneLog(): boolean {
    try {
      return fs.statSync(this.to.db).isFile();
    } catch {
      return false;
    }
  }

  /** Whether group's log is there (every group's: the home's one database). */
  hasLog(): boolean {
    return fs.existsSync(this.to.db);
  }

  /** The events put in `group`'s log, each with `properties` beside its own (the call's win, a null one left out),
   * `types` declared first. An Error saying NO_DATABASE (none yet), LOG_DOWN, or the service's refusal. */
  async insert(
    group: string,
    events: Record<string, unknown>[],
    properties: Record<string, unknown>,
    types: EventType[],
  ) {
    if (!fs.existsSync(this.to.db)) throw new Error(`${NO_DATABASE} ${group}`);
    const evs = events.map((e) => {
      if (!e || typeof e !== "object" || typeof e.type !== "string" || !e.type || !("payload" in e))
        throw new Error(`not an event: ${JSON.stringify(e).slice(0, 120)}`);
      const own = e.properties && typeof e.properties === "object" && !Array.isArray(e.properties) ? e.properties : {};
      const props = Object.fromEntries(
        Object.entries({ ...own, ...properties }).filter(([, v]) => v !== null && v !== undefined),
      );
      return {
        type: e.type,
        id: e.id || null,
        payload: e.payload,
        ...(typeof e.text === "string" ? { text: e.text } : {}),
        ...(typeof e.tokens === "number" && Number.isInteger(e.tokens) ? { tokens: e.tokens } : {}),
        properties: props,
      };
    });
    const tag = { gatherer: group };
    try {
      const todo = types.filter((t) => !this.declared.has(sortedJson(t)));
      if (todo.length) {
        await this.to.log("declare", { db: this.to.db, types: todo, tag });
        for (const t of todo) this.declared.add(sortedJson(t));
      }
      return await this.to.log("insert", {
        db: this.to.db,
        events: evs,
        add_types: true,
        given: Object.keys(properties).sort(),
        tag,
      });
    } catch (err) {
      const message = (err as Error)?.message ?? String(err);
      if (message.includes("no database")) throw new Error(`${NO_DATABASE} ${group}`, { cause: err });
      if (down(err)) throw new Error(`${LOG_DOWN}: ${message}`, { cause: err });
      throw err;
    }
  }
}

function sortedJson(v: unknown): string {
  return JSON.stringify(v, (_k, x) =>
    x && typeof x === "object" && !Array.isArray(x)
      ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
      : x,
  );
}

type Item = Write | { flush: () => void } | null;

/** The writes, in order (module doc). */
export class Writer {
  readonly log: EventsLog;
  private to: WriteTo;
  private written: (group: string, events: Record<string, unknown>[]) => void;
  private queue: Item[] = [];
  private wake: (() => void) | null = null;
  readonly held = new Map<string, Write[]>();
  private closed = false;
  private done: Promise<void>;

  constructor(to: WriteTo, written: (group: string, events: Record<string, unknown>[]) => void) {
    this.to = to;
    this.log = new EventsLog(to);
    this.written = written;
    this.done = this.writing();
  }

  put(w: Write): void {
    if (this.closed) return;
    this.queue.push(w);
    this.wake?.();
  }

  /** Everything handed to be written so far, written (a write held for a group with no database yet is not waited
   * for: it can't be read either); at once, closed. */
  flush(): Promise<void> {
    if (this.closed) return Promise.resolve();
    return new Promise((resolve) => {
      this.queue.push({ flush: resolve });
      this.wake?.();
    });
  }

  /** What is left to write written, then no more (`ms` at most). */
  async close(ms = 10_000): Promise<void> {
    if (this.closed) return;
    this.queue.push(null);
    this.wake?.();
    this.closed = true;
    await Promise.race([this.done, new Promise((r) => setTimeout(r, ms).unref())]);
  }

  private next(timeoutMs: number | null): Promise<Item | "empty"> {
    if (this.queue.length) return Promise.resolve(this.queue.shift() as Item);
    return new Promise((resolve) => {
      let timer: NodeJS.Timeout | null = null;
      this.wake = () => {
        this.wake = null;
        if (timer) clearTimeout(timer);
        resolve(this.queue.shift() as Item);
      };
      if (timeoutMs !== null)
        timer = setTimeout(() => {
          this.wake = null;
          resolve("empty");
        }, timeoutMs);
    });
  }

  private async writing(): Promise<void> {
    for (;;) {
      let item: Item | "empty" | false = await this.next(this.held.size ? HELD_RETRY * 1000 : null);
      if (item === "empty") {
        await this.retryHeld();
        continue;
      }
      const batch: Write[] = [];
      while (item && typeof item === "object" && "group" in item) {
        batch.push(item);
        if (batch.length >= WRITES_TOGETHER) {
          item = false;
          break;
        }
        item = this.queue.length ? (this.queue.shift() as Item) : false;
      }
      let n = 0;
      while (n < batch.length) {
        const group = batch[n].group;
        let m = n;
        while (m < batch.length && batch[m].group === group) m += 1;
        const run = batch.slice(n, m);
        n = m;
        if (this.held.has(group)) {
          for (const w of run) this.hold(w);
          await this.retryHeld();
        } else await this.writeRun(run);
      }
      if (item === null) {
        for (const [group, held] of this.held)
          this.to.say(`platform: apps' ${held.length} record(s) not kept in ${group}: it has no database yet`);
        return;
      }
      if (item && typeof item === "object" && "flush" in item) item.flush();
    }
  }

  private async writeRun(run: Write[]): Promise<void> {
    if (run.length === 1) {
      await this.writeOne(run[0]);
      return;
    }
    const group = run[0].group;
    const events: Record<string, unknown>[] = [];
    const types: EventType[] = [];
    const seen = new Set<string>();
    for (const w of run) {
      for (const e of w.events) {
        const own = e.properties && typeof e.properties === "object" ? (e.properties as Record<string, unknown>) : {};
        events.push({ ...e, properties: { ...own, ...w.properties } });
      }
      for (const t of w.types) {
        const k = sortedJson(t);
        if (!seen.has(k)) {
          seen.add(k);
          types.push(t);
        }
      }
    }
    try {
      await this.log.insert(await this.to.runsUnder(group), events, {}, types);
    } catch (err) {
      const message = String((err as Error)?.message ?? err);
      if (message.includes(NO_DATABASE) || message.includes(LOG_DOWN)) {
        for (const w of run) this.hold(w);
        return;
      }
      for (const w of run) await this.writeOne(w);
      return;
    }
    this.written(group, events);
  }

  /** One write -> false if its group has no database yet (held, then). */
  private async writeOne(w: Write): Promise<boolean> {
    try {
      await this.log.insert(await this.to.runsUnder(w.group), w.events, w.properties, w.types);
    } catch (err) {
      const message = String((err as Error)?.message ?? err);
      if (message.includes(NO_DATABASE) || message.includes(LOG_DOWN)) {
        this.hold(w);
        return false;
      }
      this.to.say(
        `platform: apps' ${w.events.map((e) => String(e.type)).join(", ")} not kept in ${w.group}: ${message}`,
      );
    }
    this.written(w.group, w.events);
    return true;
  }

  private hold(w: Write): void {
    const held = this.held.get(w.group) ?? [];
    this.held.set(w.group, held);
    held.push(w);
    if (held.length > HELD_MAX) held.shift();
  }

  /** Each group's held writes, in order, once its database is there. */
  private async retryHeld(): Promise<void> {
    for (const group of [...this.held.keys()]) {
      if (!this.log.hasLog()) continue;
      const held = this.held.get(group) as Write[];
      this.held.delete(group);
      for (let n = 0; n < held.length; n++) {
        if (!(await this.writeOne(held[n]))) {
          // (held again: the rest after it, as they were)
          this.held.set(group, [...(this.held.get(group) ?? []), ...held.slice(n + 1)]);
          break;
        }
      }
    }
  }
}

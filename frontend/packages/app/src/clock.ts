// (DESIGN.md, step 28, C4) A connected app's own clock, as lighthouse_app's clock.py is a Python one's: its manifest's
// [[schedules]] run by its library, connected or not, on the platform's rules (apps/schedules.ts) -- looked at every
// TICK, a schedule first seen running from its next time, a run due once its time passed and it hasn't run since (one
// that doesn't catch up skipping a run more than GRACE late), one run of a schedule at a time, a handler's seconds
// trying it again (RETRY_MIN at least), a failure RETRY_ON_ERROR later, a newer due time taking the place of one still
// tried. What it keeps, in <home>/apps/<name>/data/.lighthouse_schedules.json (its data folder on this machine).
import fs from "node:fs";
import path from "node:path";
import { lastDue, parseSchedule, type Schedule } from "@lighthouse/protocol";
import { homeOf } from "./dial.ts";

export const TICK = 30_000; // ms between looks
export const FIRST_WAIT = 5_000; // and before the first
export const GRACE = 300; // seconds late a run of a schedule that doesn't catch up may still be
export const RETRY_MIN = 30;
export const RETRY_ON_ERROR = 600;
export const ERROR_CHARS = 400;
export const FILE = ".lighthouse_schedules.json";

type State = Record<string, Record<string, unknown>>;

/** The [[schedules]] of a manifest's data, each read as the manifest reads it. Error: one that doesn't read. */
export function schedulesOf(manifest: Record<string, unknown>): Schedule[] {
  const fail = (key: string, why: string): never => {
    throw new Error(`schedules: ${key}: ${why}`);
  };
  return ((manifest.schedules as unknown[]) || []).map((d, i) => parseSchedule(d, i, fail));
}

/** Where app `name`'s schedules are kept (module doc). */
export const clockFile = (name: string): string => path.join(homeOf(), "apps", name, "data", FILE);

export class Clock {
  readonly schedules: Schedule[];
  readonly file: string;
  state: State;
  #run: (name: string, due: number) => Promise<unknown> | unknown;
  #now: () => number;
  #running = new Set<string>();
  #timer: NodeJS.Timeout | null = null;
  #stopped = false;

  constructor(
    schedules: Schedule[],
    run: (name: string, due: number) => Promise<unknown> | unknown,
    file: string,
    now: () => number = () => Date.now() / 1000,
  ) {
    this.schedules = schedules;
    this.file = file;
    this.#run = run;
    this.#now = now;
    this.state = this.#read();
  }

  start(): this {
    if (this.schedules.length && !this.#timer && !this.#stopped) {
      const look = (): void => {
        if (this.#stopped) return;
        try {
          this.tick();
        } catch (e) {
          console.error(e); // a look that fails is tried again at the next
        }
        this.#timer = setTimeout(look, TICK);
        this.#timer.unref();
      };
      this.#timer = setTimeout(look, FIRST_WAIT);
      this.#timer.unref();
    }
    return this;
  }

  close(): void {
    this.#stopped = true;
    if (this.#timer) clearTimeout(this.#timer);
  }

  /** One look (module doc) -> the runs started, each to be awaited (a test's) as `runs`. */
  tick(at = this.#now()): { started: string[]; runs: Promise<void>[] } {
    const started: string[] = [];
    const runs: Promise<void>[] = [];
    let changed = false;
    for (const s of this.schedules) {
      const st = this.state[s.name];
      if (st === undefined) {
        this.state[s.name] = { ran: at, pending: null, retry_at: null, last: null };
        changed = true;
        continue;
      }
      const due = lastDue(s, at);
      if (due !== null && due > Number(st.ran || 0) && due > Number(st.pending || 0)) {
        if (!s.catch_up && at - due > GRACE)
          Object.assign(st, { ran: due, pending: null, retry_at: null, last: { at, due, ok: false, skipped: true } });
        else Object.assign(st, { pending: due, retry_at: null });
        changed = true;
      }
      const pending = st.pending as number | null | undefined;
      if (pending === null || pending === undefined || this.#running.has(s.name) || Number(st.retry_at || 0) > at)
        continue;
      this.#running.add(s.name);
      started.push(s.name);
      runs.push(this.#one(s.name, pending));
    }
    if (changed) this.#save();
    return { started, runs };
  }

  async #one(name: string, due: number): Promise<void> {
    let retry: number | null = null;
    let error: string | null = null;
    try {
      const got = await this.#run(name, due);
      if (typeof got === "number") retry = Math.max(RETRY_MIN, got);
    } catch (e) {
      retry = RETRY_ON_ERROR;
      error = `${(e as Error)?.name ?? "Error"}: ${(e as Error)?.message ?? e}`.slice(0, ERROR_CHARS);
    }
    const now = this.#now();
    this.#running.delete(name);
    const st = (this.state[name] ??= { ran: 0, pending: null, retry_at: null, last: null });
    st.last = { at: now, due, ok: retry === null, retry, error };
    if (st.pending === due) {
      if (retry === null) Object.assign(st, { ran: due, pending: null, retry_at: null });
      else st.retry_at = now + retry;
    } else if (retry === null) st.ran = Math.max(Number(st.ran || 0), due);
    this.#save();
  }

  #read(): State {
    try {
      const got = JSON.parse(fs.readFileSync(this.file, "utf8")) as unknown;
      if (!got || typeof got !== "object" || Array.isArray(got)) return {};
      return Object.fromEntries(Object.entries(got).filter(([, v]) => v && typeof v === "object")) as State;
    } catch {
      return {};
    }
  }

  #save(): void {
    if (this.#stopped) return;
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = `${this.file}.${process.pid}.tmp`;
      fs.writeFileSync(tmp, JSON.stringify(this.state, null, 1));
      fs.renameSync(tmp, this.file);
    } catch {
      // (kept in memory; written at the next change)
    }
  }
}

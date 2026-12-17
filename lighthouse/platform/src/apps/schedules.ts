// The apps' schedules, run (lighthouse_interface's schedules.py; application_layer/server/app_schedules.py, its rules):
// while the platform runs, each app's [[schedules]] are looked at every TICK seconds of the clock on the wall, and a
// run that is due calls its backend's `scheduled(name, due)` -- the backend started for it, if no one had used the app
// yet.
//
//   new Schedules(o)   the apps' schedules: `start()` its looks, `close()` them; `tick(now)` one look (what the timer
//                      does, and what tests ask)
//
// When a run happens:
//   - Looks start a minute after the platform does (FIRST_WAIT), not to add to the reads of its start.
//   - A schedule seen for the first time runs at its next time, never at one before it: an app just found, or just
//     given a schedule, doesn't run what it would have run in the past.
//   - A run is due once its time has passed and it hasn't run since -- the platform wasn't running, or the computer was
//     asleep: the clock on the wall is read on every look, so a look after the computer wakes finds it due. A schedule
//     that doesn't `catch_up` skips a run more than GRACE late instead.
//   - Only for an app with an open instance in some gatherer (every gatherer's records read once, first): an app nobody
//     has open does nothing. Its run waits, and runs once one is opened. (Step 43, I5b) With several Lighthouse instances
//     of one server, an instance this one owns: each runs an app's schedules for its own instances alone, never for one
//     it only lists (timed work runs where it belongs; the server runs none). Unless the reader keeps the app running
//     in the background (settings.ts's `background`, Settings' Apps page): then its runs go on with none open, until
//     the reader stops it (the Dock's menu) -- stopped, it runs again once an instance is opened.
//   - Never for an app that connected (step 28): it runs its own schedules on its own clock (lighthouse_app's clock.py),
//     connected or not.
//   - One run of a schedule at a time. Its backend's answer, a number of seconds, tries the same run again that much
//     later (RETRY_MIN at least); an exception, RETRY_ON_ERROR later. A newer due time takes the place of a run still
//     being tried, so one that never succeeds stops at the next.
//
// What it keeps, per app and schedule ("<app>/<schedule>"), in <home>/app_schedules.json: when it last ran (`ran`, the
// due time of the last run done or skipped), the run waiting to be done (`pending`, its due time) and when it is tried
// again (`retry_at`), and how the last try went (`last`: {at, due, ok, retry, error}). A file of the platform's own,
// not events: a schedule is an app's, in no one gatherer, and the host's records are each a gatherer's.
import fs from "node:fs";
import path from "node:path";
import { lastDue, nextDue, type Manifest } from "@lighthouse/protocol";
import { fileJson } from "../shared/home_folder.ts";
import type { Apps } from "./apps.ts";

export const TICK = 30; // seconds between looks
export const FIRST_WAIT = 60; // and before the first: the platform's own reads as it starts go first
export const GRACE = 300; // how late a run of a schedule that doesn't catch up may still be
export const RETRY_MIN = 30; // the soonest a run is tried again, whatever its backend says
export const RETRY_ON_ERROR = 600; // a run that raised, tried again this much later
export const ERROR_CHARS = 400;

export type State = Record<string, Record<string, unknown>>;

export interface ScheduleHost {
  /** every app found, by name */
  apps(): Map<string, Manifest>;
  /** the apps with an open instance somewhere */
  openApps(): Set<string>;
  /** the apps kept running with none open (the reader's choice, and not stopped) */
  backgroundApps(): Set<string>;
  /** the app's backend's `scheduled(schedule, due)` -> seconds to try again in, or null: done */
  scheduled(app: string, schedule: string, due: number): Promise<number | null>;
  /** every group's records read, once (`groups` named, or every group's) */
  load(groups: string[] | null): Promise<void>;
}

export class Schedules {
  readonly file: string;
  clock: () => number;
  state: State;
  readonly running = new Set<string>();
  private host: ScheduleHost;
  private groups: (() => string[]) | null;
  private wait: boolean;
  private loaded = false;
  private stopped = false;
  private timer: NodeJS.Timeout | null = null;
  private runs = new Set<Promise<void>>();

  /** `wait`: a run is waited for by the look that starts it (a test's); else each goes on its own. `groups`: the
   * groups whose records are read before the first look (null: every group). */
  constructor(o: {
    host: ScheduleHost;
    file: string;
    clock: () => number;
    groups?: (() => string[]) | null;
    wait?: boolean;
  }) {
    this.host = o.host;
    this.file = o.file;
    this.clock = o.clock;
    this.groups = o.groups ?? null;
    this.wait = !!o.wait;
    this.state = this.read();
  }

  start(): this {
    this.timer = setTimeout(() => void this.looking(), FIRST_WAIT * 1000);
    this.timer.unref();
    return this;
  }

  close(): void {
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
  }

  private async looking(): Promise<void> {
    if (this.stopped) return;
    try {
      await this.tick();
    } catch (err) {
      process.stderr.write(`${(err as Error).stack ?? err}\n`); // a look that fails is tried again at the next
    }
    if (this.stopped) return;
    this.timer = setTimeout(() => void this.looking(), TICK * 1000);
    this.timer.unref();
  }

  /** One look at every app's schedules: what is due is marked so, and each run that can go now is started -> the runs
   * started ("<app>/<schedule>"). */
  async tick(now?: number): Promise<string[]> {
    const at = now ?? this.clock();
    await this.loadAll();
    const started: string[] = [];
    const apps = [...this.host.apps()]
      .filter(([, m]) => m.schedules.length)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    const open = this.host.openApps();
    const kept = this.host.backgroundApps();
    let changed = false;
    const waits: Promise<void>[] = [];
    for (const [name, m] of apps) {
      for (const s of m.schedules) {
        const key = `${name}/${s.name}`;
        const st = this.state[key];
        if (st === undefined) {
          this.state[key] = { ran: at, pending: null, retry_at: null, last: null }; // first seen: from its next time on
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
        const go =
          pending !== null &&
          pending !== undefined &&
          !this.running.has(key) &&
          (open.has(name) || kept.has(name)) &&
          Number(st.retry_at || 0) <= at;
        if (!go) continue;
        this.running.add(key);
        started.push(key);
        const run = this.run(key, name, s.name, pending as number);
        if (this.wait) waits.push(run);
        else {
          this.runs.add(run);
          void run.finally(() => this.runs.delete(run));
        }
      }
    }
    if (changed) this.save();
    for (const w of waits) await w;
    return started;
  }

  private async run(key: string, name: string, schedule: string, due: number): Promise<void> {
    let retry: number | null = null;
    let error: string | null = null;
    try {
      const got = await this.host.scheduled(name, schedule, due);
      if (got !== null) retry = Math.max(RETRY_MIN, Number(got));
    } catch (err) {
      retry = RETRY_ON_ERROR;
      error =
        `${(err as Error)?.name === "AppError" ? "AppError" : ((err as Error)?.name ?? "Error")}: ${(err as Error)?.message ?? err}`.slice(
          0,
          ERROR_CHARS,
        );
    }
    const now = this.clock();
    this.running.delete(key);
    const st = (this.state[key] ??= { ran: 0, pending: null, retry_at: null, last: null });
    st.last = { at: now, due, ok: retry === null, retry, error };
    if (st.pending === due) {
      // not overtaken by a newer due time meanwhile
      if (retry === null) Object.assign(st, { ran: due, pending: null, retry_at: null });
      else st.retry_at = now + retry;
    } else if (retry === null) st.ran = Math.max(Number(st.ran || 0), due);
    this.save();
  }

  /** An app's schedules as they stand: {schedule: {ran, pending, retry_at, last, next}}. */
  status(name: string): Record<string, Record<string, unknown>> {
    const m = this.host.apps().get(name);
    if (!m) return {};
    const now = this.clock();
    return Object.fromEntries(
      m.schedules.map((s) => [s.name, { ...(this.state[`${name}/${s.name}`] ?? {}), next: nextDue(s, now) }]),
    );
  }

  private async loadAll(): Promise<void> {
    if (this.loaded) return;
    this.loaded = true;
    try {
      await this.host.load(this.groups ? this.groups() : null);
    } catch {
      // a gatherer that can't be read has no instances to run for
    }
  }

  private read(): State {
    let got: unknown;
    try {
      got = JSON.parse(fs.readFileSync(this.file, "utf8"));
    } catch {
      return {};
    }
    if (!got || typeof got !== "object" || Array.isArray(got)) return {};
    return Object.fromEntries(
      Object.entries(got as Record<string, unknown>).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v)),
    ) as State;
  }

  private save(): void {
    if (this.stopped) return; // closed: its home may be going
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = `${this.file}.${process.pid}.tmp`;
      fs.writeFileSync(tmp, fileJson(this.state, true));
      fs.renameSync(tmp, this.file);
    } catch {
      // (kept in memory; written at the next change)
    }
  }
}

/** What the apps' schedules ask of the host (schedules.ts): the apps found, those open somewhere, a run of one,
 * every group's records read (`groups`, or every group of the home: AgentAPI's `group_names`). */
export function scheduleHostOf(host: Apps): ScheduleHost {
  return {
    apps: () =>
      new Map(
        [...host.hostedApps]
          .filter(([n]) => !host.o.installed.connected?.holds(n)) // (step 28: a connected app keeps its own time)
          .map(([n, h]) => [n, h.manifest]),
      ),
    openApps: () =>
      new Set(
        host.places
          .all()
          .filter((i) => !host.lighthouses?.elsewhere(i.id))
          .map((i) => i.app),
      ), // (I5b: own)
    backgroundApps: () =>
      new Set(
        [...host.hostedApps].filter(([, h]) => host.settings.background(h.manifest) === "running").map(([n]) => n),
      ),
    scheduled: async (app, schedule, due) => (await host.backend(app)).scheduled(schedule, due),
    load: async (groups) => {
      const names = groups ?? ((await host.o.agents.call("group_names", {})) as string[]);
      await host.places.load(names);
    },
  };
}

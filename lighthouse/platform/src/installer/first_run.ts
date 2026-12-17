// A home's first run (DESIGN.md, "Apps: plan" E; application_layer/installer/first_run.py, its rules): the apps of
// Lighthouse's index marked `default` -- Lighthouse comes with no app of its own -- installed from git in the background as
// the platform starts on a home that never had them, the platform usable at once; the Apps page shows each one
// installing, installed, or failed with why (no network, no access to a private repository: installing.ts's
// `gitFailed`), with a retry.
//
// The home's mark, <home>/first_run.json -- {"done": <when>, "apps": {name: {state, error, at}}} -- is written once
// every default was tried, whatever came of each, so an app the user uninstalls after is never installed again, and one
// that failed stays so (on the Apps page, with its retry) until the user retries it. A default found already
// (installed by hand, or on LIGHTHOUSE_APPS_PATH) counts as installed. A platform stopped before every default was tried
// tries them again at its next start: those installed by then are found.
//
// Only the platform `lighthouse start` runs does it (--first-run, its default); the harness's platforms never do
// (--no-first-run), nor read an index (LIGHTHOUSE_APPS_INDEX empty).
//
//   new FirstRun(o)         one platform's, of its home (`told`: the page told of each change)
//     .start()              the defaults not tried yet installed, one after another, in the background -- unless the
//                           home has its mark -> their names
//     .retry(name)          an app of the index installed now as a default is, after those waiting (the Apps page's
//                           Retry of one that failed) -> {name, state}
//     .states()             {name: {state: "waiting" | "installing" | "installed" | "failed", error}}: this run's, and
//                           the failures the mark kept
import fs from "node:fs";
import path from "node:path";
import type { FoundChanges } from "../interfaces/installer.ts";
import type { Clock } from "../shared/clock.ts";
import { InstallError, type IndexEntry, type Installing } from "./installing.ts";

export const MARK = "first_run.json";

export interface RunState {
  state: string;
  error: string;
}

/** `value` as json.dump(value, indent=1, sort_keys=True) writes it: its keys sorted, every character past ASCII
 * escaped. */
export function sortedJson(value: unknown): string {
  const sort = (v: unknown): unknown =>
    Array.isArray(v)
      ? v.map(sort)
      : v && typeof v === "object"
        ? Object.fromEntries(
            Object.keys(v as object)
              .sort()
              .map((k) => [k, sort((v as Record<string, unknown>)[k])]),
          )
        : v;
  return JSON.stringify(sort(value), null, 1).replace(
    /[\u007f-￿]/g,
    (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`,
  );
}

export class FirstRun {
  private home: string;
  private installing: Installing;
  private clock: Clock;
  /** the apps found now (any app found counts as installed) */
  private found: () => ReadonlySet<string>;
  /** the apps found again (after an install, or a failure: installed meanwhile by the user?) */
  private refind: () => FoundChanges;
  private told: () => void;
  private states_ = new Map<string, RunState>();
  private queue: IndexEntry[] = [];
  private running = false;
  /** the defaults this run tries: the mark written once all were */
  private first: string[] | null = null;
  private idle: Promise<void> = Promise.resolve();

  constructor(o: {
    home: string;
    installing: Installing;
    clock: Clock;
    found: () => ReadonlySet<string>;
    refind: () => FoundChanges;
    told?: () => void;
  }) {
    this.home = o.home;
    this.installing = o.installing;
    this.clock = o.clock;
    this.found = o.found;
    this.refind = o.refind;
    this.told = o.told ?? (() => undefined);
  }

  get markPath(): string {
    return path.join(this.home, MARK);
  }

  /** The home's mark ({} if it has none, or it can't be read). */
  readMark(): Record<string, unknown> {
    try {
      const got: unknown = JSON.parse(fs.readFileSync(this.markPath, "utf8"));
      return got && typeof got === "object" && !Array.isArray(got) ? (got as Record<string, unknown>) : {};
    } catch {
      return {};
    }
  }

  states(): Record<string, RunState> {
    const out: Record<string, RunState> = {};
    const apps = this.first === null ? this.readMark().apps : null;
    if (apps && typeof apps === "object" && !Array.isArray(apps))
      for (const [n, s] of Object.entries(apps as Record<string, unknown>)) {
        if (!s || typeof s !== "object" || Array.isArray(s)) continue;
        const d = s as Record<string, unknown>;
        if (d.state === "failed") out[n] = { state: str(d.state), error: str(d.error ?? "") };
      }
    for (const [n, s] of this.states_) out[n] = { state: s.state, error: s.error };
    return out;
  }

  /** The defaults installed in the background, if the home has no mark -> their names (none: nothing to do). */
  start(): string[] {
    if (this.readMark().done) return [];
    const defaults = this.installing.index().filter((e) => e.default);
    if (!defaults.length) return [];
    this.first = defaults.map((e) => e.name);
    for (const e of defaults) this.states_.set(e.name, { state: "waiting", error: "" });
    this.queue.push(...defaults);
    this.run();
    return defaults.map((e) => e.name);
  }

  retry(name: string): { name: string; state: string } {
    const entry = this.installing.index().find((e) => e.name === name);
    if (!entry) throw new InstallError(`${name} isn't in Lighthouse's index`);
    const now = this.states_.get(name)?.state;
    if (now !== "waiting" && now !== "installing") {
      this.states_.set(name, { state: "waiting", error: "" });
      this.queue.push(entry);
    }
    this.run();
    this.tell();
    return { name, state: this.states()[name]?.state || "waiting" };
  }

  /** Settled: every app waiting tried (a test's, and a stop's). */
  settled(): Promise<void> {
    return this.idle;
  }

  // -- in the background, one at a time

  private run(): void {
    if (this.running) return;
    this.running = true;
    this.idle = new Promise<void>((resolve) => {
      setImmediate(() => void this.installingAll().finally(resolve));
    });
  }

  private async installingAll(): Promise<void> {
    try {
      for (;;) {
        const entry = this.queue.shift();
        if (!entry) return;
        this.states_.set(entry.name, { state: "installing", error: "" });
        this.tell();
        const [state, error] = await this.install(entry);
        this.states_.set(entry.name, { state, error });
        const done =
          this.first !== null &&
          this.first.every((n) => ["installed", "failed"].includes(this.states_.get(n)?.state ?? ""));
        this.keep(entry.name, state, error, done);
        this.tell();
      }
    } finally {
      this.running = false;
    }
  }

  /** One app of the index installed from its source -> [state, why it failed]. */
  private async install(entry: IndexEntry): Promise<[string, string]> {
    const name = entry.name;
    if (this.found().has(name)) return ["installed", ""];
    try {
      const st = await this.installing.stage(entry.source);
      try {
        if (st.manifest.name !== name)
          throw new InstallError(`${entry.source} is the app ${st.manifest.name}, not ${name}`);
        await this.installing.install(st.id);
      } finally {
        this.installing.discard(st.id);
      }
    } catch (err) {
      if (err instanceof InstallError) {
        this.refind();
        if (this.found().has(name)) return ["installed", ""]; // installed meanwhile, by the user: so it is
        return ["failed", err.message];
      }
      return ["failed", `${(err as Error)?.name || "Error"}: ${(err as Error)?.message ?? err}`];
    }
    this.refind();
    return ["installed", ""];
  }

  /** The mark: this app's outcome kept in it once it is written, and written once every default was tried. */
  private keep(name: string, state: string, error: string, done: boolean): void {
    const mark = this.readMark();
    if (!mark.done && !done) return;
    const apps: Record<string, unknown> =
      mark.apps && typeof mark.apps === "object" && !Array.isArray(mark.apps)
        ? (mark.apps as Record<string, unknown>)
        : {};
    if (done && !mark.done) {
      for (const [n, s] of this.states_) if ((this.first ?? []).includes(n)) apps[n] = { ...s, at: this.clock.now() };
      mark.done = this.clock.now();
    }
    apps[name] = { state, error, at: this.clock.now() };
    mark.apps = apps;
    fs.mkdirSync(path.dirname(this.markPath), { recursive: true });
    const tmp = `${this.markPath}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, sortedJson(mark));
    fs.renameSync(tmp, this.markPath);
  }

  private tell(): void {
    try {
      this.told();
    } catch {
      // (the page told or not, the installs go on)
    }
  }
}

function str(v: unknown): string {
  return typeof v === "string" ? v : String(v);
}

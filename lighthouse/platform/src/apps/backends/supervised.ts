// An app's backend as a process of its machine's supervisor (DESIGN.md, step 23, 6): started through the supervisor of
// the machine its instance runs on -- `output: "stream"`, `framing: "messages"`, `restart: "always"`, and, for an app
// asking `processes`, `client: true` (its own token, so the processes it starts are its own) -- and the apps' protocol
// spoken over the supervisor's `stream` to it. The supervisor restarts it when it dies (backing off as it keeps dying
// young), keeps its stderr in its log (<home>/apps/<name>/log, appended to: no rotation of the platform's), and keeps
// it running while the platform restarts: the platform attaches a stream to it again.
//
// A process's output goes to its stream only while one is attached (none: dropped), so a backend just started could
// say its hello before the platform's stream is there. Each is started behind a GATE -- `sh -c 'read -r _; exec
// "$@"'` -- that lets it run once the platform's first message, `{}` (a message of no call, which a running backend
// passes over), reaches its stdin: its hello then always finds the stream. What the platform knows of the process it
// has talked to is kept in the process's labels -- the pid that said hello, and whether its library takes a reattach
// -- so a platform started again tells the process it finds (the same pid) from one the supervisor started anew: the
// first REATTACHED (connection.ts's `reattach`: Lighthouse's hello with `reattach`, the app's hello again; its state and
// what it runs kept), or restarted where its library takes none.
//
// And the code it runs, where its app's installer recorded one (`INSTALLED`: installing.ts's `installedCode`, its
// commit or its files' hash): labelled as it is started, and again as its gate opens (what it reads then is what it
// runs). One that has said its hello and runs code other than its app's now -- its app updated since, a platform
// before this one not told or gone -- is started again, as one made otherwise is; one with no such label (started
// before the label was) is attached to, as before, and labelled at its next start. Its app's code changed while it is
// attached, the host stops it (apps.ts's `find`); a process left running by a platform before, by name (`stopLeft`).
//
//     SupervisedProcess   a BackendProcess (process.ts: connection, request, stop, detach, conn, up), the process
//                         the supervisor's: its stream attached, the hellos said -- the gate opened and its hello read, for
//                         a process that has said none; and one that has, another attachment's -- then served until
//                         its stream ends, and attached again while it is not stopped
//     backendProcess(o, sup)   an app's backend on the home: the process of the supervisor the platform runs under
//                         (hosted.ts refuses where it runs under none: the platform starts no process itself)
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { failure, type LighthouseError } from "@lighthouse/protocol";
import type { SupervisorCalls } from "../../interfaces/services.ts";
import { Connection, g, refusal, type Serve } from "./connection.ts";
import { commandOf, Log, START_WAIT, STOP_WAIT, VERSION, type BackendProcess } from "./process.ts";

/** The gate a backend starts behind (module doc): its first line read, then the backend run in its place. */
export const GATE = ["/bin/sh", "-c", 'IFS= read -r _ || exit 0; exec "$@"', "lighthouse-app"];
/** The platform's first message to a process that has said no hello: it opens the gate, and a backend passes it over. */
export const OPEN = {};
/** seconds between two attachments of a stream (the process not running: being restarted) */
export const AGAIN = [0.2, 0.5, 1, 2, 5];
/** its labels: the pid that said its hello, and whether it takes a reattach (module doc); what it was started as
 * (`MADE`: its command and folder, hashed -- one started otherwise, by an app since updated, is started again) */
export const SAID = "said_hello";
export const TAKES = "reattach";
export const MADE = "made";
/** its label: the installed code it runs (module doc) */
export const INSTALLED = "installed";

/** The supervisor's name for app `app`'s backend's process. */
export function processOf(app: string): string {
  return `app-${app}`;
}

/** App `app`'s backend's process the supervisor `sup` runs, stopped (not restarted) and collected where it runs -- one a
 * platform before this one left running, which this one holds none of (module doc). Anything else `sup` runs is
 * untouched; none there, or the supervisor gone: nothing to do. */
export async function stopLeft(sup: SupervisorCalls, app: string): Promise<void> {
  const name = processOf(app);
  try {
    const p = (await sup.list()).find((x) => x.name === name && x.labels?.kind === "app" && x.labels?.app === app);
    if (p === undefined) return;
    if (p.state !== "exited") {
      await sup.stop(name);
      await sup.wait(name, STOP_WAIT * 2);
    }
    await sup.collect(name);
  } catch {
    // (none there, started again meanwhile, or the supervisor gone)
  }
}

export class SupervisedProcess implements BackendProcess {
  readonly name: string;
  readonly folder: string;
  readonly command: string[];
  /** what is run: its command, a Python in it resolved (process.ts's commandOf, the home's); none given, the command */
  readonly run: string[];
  /** the code its app has installed now (INSTALLED); null: none recorded */
  readonly installed: () => string | null;
  readonly serve: Serve;
  readonly calls: string[];
  readonly log: Log;
  readonly env: NodeJS.ProcessEnv;
  /** its process's name, the supervisor's */
  readonly process: string;
  label = "";
  conn: Connection | null = null;
  refused: string | null = null;
  why = "";
  starts = 0;
  stopping = false;
  readonly up: (() => void)[] = [];
  private sup: SupervisorCalls;
  private client: boolean;
  private logThere: string;
  private pidNow: number | null = null;
  private attaching: Promise<void> | null = null;
  /** let go of, the platform ending (`detach`): attached no more, its process running on */
  private letGo = false;
  private changed: (() => void)[] = [];

  constructor(o: {
    name: string;
    folder: string;
    command: readonly string[];
    /** what is run in its place (`run`); none, the command */
    run?: readonly string[];
    serve: Serve;
    calls: string[];
    log: Log;
    env: NodeJS.ProcessEnv;
    supervisor: SupervisorCalls;
    /** its own supervisor token (`client: true`): an app asking `processes` */
    client?: boolean;
    /** where the supervisor keeps its stderr (another machine's: a file there); none, `log`'s file */
    logThere?: string;
    /** the code its app has installed now (INSTALLED); none: none recorded */
    installed?: () => string | null;
  }) {
    this.name = o.name;
    this.folder = o.folder;
    this.command = [...o.command];
    this.run = [...(o.run ?? o.command)];
    this.serve = o.serve;
    this.calls = o.calls;
    this.log = o.log;
    this.env = o.env;
    this.sup = o.supervisor;
    this.client = !!o.client;
    this.logThere = o.logThere ?? o.log.file;
    this.process = processOf(o.name);
    this.installed = o.installed ?? (() => null);
  }

  get pid(): number | null {
    return this.pidNow;
  }

  /** What it was made of: its command (the manifest's, not `run`) and folder, hashed (MADE). */
  made(): string {
    return createHash("sha256")
      .update(JSON.stringify([this.command, this.folder]))
      .digest("hex")
      .slice(0, 16);
  }

  /** What it is started as: the gate, then what is run (`run`), in its folder, its stderr in its log. */
  spec(): Record<string, unknown> {
    const code = this.installed();
    return {
      name: this.process,
      argv: [...GATE, ...this.run],
      env: Object.fromEntries(Object.entries(this.env).filter((kv): kv is [string, string] => kv[1] !== undefined)),
      cwd: this.folder,
      output: "stream",
      framing: "messages",
      restart: "always",
      log: this.logThere,
      labels: { kind: "app", app: this.name, [MADE]: this.made(), ...(code !== null ? { [INSTALLED]: code } : {}) },
      ...(this.client ? { client: true } : {}),
    };
  }

  async connection(wait = START_WAIT): Promise<Connection> {
    const end = Date.now() + wait * 1000;
    if (this.attaching === null && !this.stopping && !this.letGo) this.attaching = this.attach();
    for (;;) {
      if (this.refused) throw failure("refused", this.refused);
      if (this.conn !== null && !this.conn.closed) return this.conn;
      if (this.stopping || this.letGo) throw failure("gone", `${this.name}'s backend is stopped`);
      const left = end - Date.now();
      if (left <= 0) throw failure("gone", `${this.name}'s backend is not running` + (this.why ? `: ${this.why}` : ""));
      await this.change(Math.min(left, 500));
    }
  }

  async request(handler: string, args: Record<string, unknown>, timeout: number | null, signal?: AbortSignal) {
    return (await this.connection()).request(handler, args, timeout, signal);
  }

  /** Stopped for good: its stream closed, and the supervisor's process stopped (not restarted). */
  async stop(): Promise<void> {
    this.stopping = true;
    this.wake();
    this.conn?.close();
    try {
      await this.sup.stop(this.process);
      await this.sup.wait(this.process, STOP_WAIT * 2);
    } catch {
      // (none there, or the supervisor gone: nothing runs)
    }
    if (this.attaching) await this.attaching;
  }

  /** Let go of, the platform ending: its stream closed, its process left running for the next platform to attach. */
  async detach(): Promise<void> {
    this.letGo = true;
    this.wake();
    this.conn?.close();
    if (this.attaching) await within(this.attaching, 2000);
  }

  // -- attaching

  /** Attached again while it is not stopped: each attachment served until its stream ends. */
  private async attach(): Promise<void> {
    let tries = 0;
    while (!this.stopping && !this.letGo && !this.refused) {
      let served = false;
      try {
        served = await this.attachOnce();
      } catch (err) {
        this.why = (err as Error).message;
      }
      if (this.stopping || this.letGo || this.refused) break;
      tries = served ? 0 : tries + 1;
      await sleep(AGAIN[Math.min(tries, AGAIN.length - 1)] * 1000);
    }
    this.attaching = null;
  }

  /** Its process there (started if it is not), its stream attached and the hellos said, served until it ends ->
   * whether it was served. */
  private async attachOnce(): Promise<boolean> {
    const listed = (await this.sup.list()).find((p) => p.name === this.process);
    if (listed !== undefined && listed.state !== "exited" && listed.labels?.[MADE] !== this.made()) {
      this.log.say(`started otherwise before (its app changed since): started again (pid ${listed.pid})`);
      await this.sup.restart(this.process, this.spec());
      return false;
    }
    const ran = listed?.labels?.[INSTALLED];
    const now = this.installed();
    const said = listed?.state === "running" && Number(listed.labels?.[SAID]) === listed.pid; // (it runs its code)
    if (said && typeof ran === "string" && now !== null && ran !== now) {
      this.log.say(`runs its app's code of before (${ran}, now ${now}): started again (pid ${listed.pid})`);
      await this.sup.restart(this.process, this.spec());
      return false;
    }
    if (listed === undefined || listed.state === "exited") {
      if (listed !== undefined) await this.sup.collect(this.process).catch(() => null);
      if (this.logThere === this.log.file) fs.mkdirSync(path.dirname(this.log.file), { recursive: true });
      const got = await this.sup.start(this.spec());
      this.starts += 1;
      this.log.say(`started by the supervisor: ${this.run.join(" ")} (pid ${got.pid})`);
      return this.attachOnce();
    }
    if (listed.state !== "running") return false; // (to be restarted by the supervisor: attached once it is)
    const [stream, pid] = await this.sup.stream(this.process);
    this.pidNow = pid;
    const conn = new Connection(
      { input: stream, output: stream, close: () => stream.destroy() },
      this.name,
      this.serve,
    );
    if (this.stopping || this.letGo) {
      conn.close();
      return false;
    }
    const ended = new Promise<string>((resolve) => conn.onEnd(resolve));
    const mine = {
      protocol: VERSION,
      calls: this.calls,
      app: this.name,
      pid: process.pid, // (1.6: the platform's process -- a reattach's, the new platform's)
      ...(this.label ? { label: this.label } : {}),
    };
    const check = (theirs: Record<string, unknown>) =>
      refusal(VERSION, theirs.protocol, `${this.name} (its lighthouse_app)`, "this Lighthouse");
    const saidBefore = Number(listed.labels?.[SAID]) === pid;
    let theirs: Record<string, unknown> | null = null;
    let error: LighthouseError | null = null;
    let opened: string | null = null;
    if (saidBefore) {
      // another attachment of a process that has said its hello: a reattach where its library takes one, else
      // restarted (an app whose library predates protocol 1.6)
      if (listed.labels?.[TAKES] !== true) {
        conn.close();
        this.log.say(`its library takes no reattach: restarted (pid ${pid})`);
        await this.sup.restart(this.process);
        return false;
      }
      await within(
        conn.reattach(mine, check).then(
          (p) => (theirs = p),
          (e: LighthouseError) => (error = e),
        ),
        START_WAIT * 1000,
      );
    } else {
      opened = this.installed(); // (what it reads as its gate opens: what it runs)
      conn.send(OPEN); // (the gate opened: its hello comes after)
      await within(
        conn.exchange(mine, check).then(
          (p) => (theirs = p),
          (e: LighthouseError) => (error = e),
        ),
        START_WAIT * 1000,
      );
    }
    if (theirs === null || this.stopping || this.letGo) {
      const err = error as LighthouseError | null;
      if (err && err.kind === "refused") this.refused = err.message;
      this.why = err ? err.message : `it said no hello within ${g(START_WAIT)} s`;
      this.log.say(`not connected: ${this.why}`);
      conn.close();
      if (this.refused)
        await this.sup.stop(this.process).catch(() => undefined); // (never started again)
      else if (!this.stopping && !this.letGo) await this.sup.restart(this.process).catch(() => undefined);
      return false;
    }
    const p = theirs as Record<string, unknown>;
    const runs = !saidBefore && opened !== null ? { [INSTALLED]: opened } : {};
    await this.sup.label(this.process, { [SAID]: pid, [TAKES]: p.reattach === true, ...runs }).catch(() => undefined);
    this.why = "";
    this.log.say(
      `${saidBefore ? "attached again" : "connected"}: ${String(p.library || "") || "its library unnamed"}, protocol ` +
        `${String(p.protocol)} (pid ${pid})`,
    );
    this.conn = conn;
    this.wake();
    for (const up of [...this.up]) setImmediate(() => up());
    const why = await ended;
    if (this.conn === conn) this.conn = null;
    this.why = why;
    this.wake();
    return true;
  }

  private change(ms: number): Promise<void> {
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        const at = this.changed.indexOf(done);
        if (at >= 0) this.changed.splice(at, 1);
        resolve();
      };
      const timer = setTimeout(done, ms);
      this.changed.push(done);
    });
  }

  private wake(): void {
    for (const fn of this.changed.splice(0)) fn();
  }
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** `p` waited for, `ms` at most -- its timer cleared once `p` settles: one left running holds the platform's process
 * (a hello's wait of START_WAIT, left: every test file that started a backend lingered 20 s after its last test). */
async function within(p: Promise<unknown>, ms: number): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([p, new Promise<void>((resolve) => (timer = setTimeout(resolve, ms)))]);
  } finally {
    clearTimeout(timer);
  }
}

/** An app's backend's process: the supervisor's the platform runs under (`supervisor`), its log the supervisor's to
 * append to (the platform's own lines among it; rotated by none). `client`: its own supervisor token (an app asking
 * `processes`). Its command run as process.ts's commandOf says: a `python` in it the app's own environment's, else
 * Lighthouse's, not the PATH's. */
export function backendProcess(
  o: {
    name: string;
    folder: string;
    command: readonly string[];
    serve: Serve;
    calls: string[];
    env: NodeJS.ProcessEnv;
    log: string;
    client: boolean;
    /** the code its app has installed now (supervised.ts's INSTALLED) */
    installed?: () => string | null;
  },
  supervisor: SupervisorCalls,
): BackendProcess {
  const run = commandOf(o.command, o.folder);
  return new SupervisedProcess({ ...o, run, log: new Log(o.log, Infinity), supervisor });
}

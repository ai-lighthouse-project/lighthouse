// Programs run as jobs of the home's supervisor (DESIGN.md, "Step 15b", step 5: a process is the supervisor's alone):
// the one way the platform runs a program -- git for an install and Go to file's list, an app's environment made by
// the Python SDK's command, a tar of an app placed on another machine, the page's build check as the platform starts.
// Nothing in lighthouse/platform/src imports node:child_process (tests/test_layers.py); a part is handed these as
// interfaces/services.ts's Jobs.
//
// A job is a process of the supervisor (lighthouse/core/supervisor/supervisor.py's `start`, the platform its client):
// its stdout an output "stream" -- read over the supervisor's `stream`, its bytes as they come, nothing kept in the
// supervisor's memory -- its stderr into a file of its own (the spec's `log`), read once it has ended, then removed;
// `restart: "never"`; `stop_signal: "KILL"`, so a job over its time is killed at once, its process group with it. A
// process's output goes to its stream only once one is attached (none: dropped), so each starts behind a GATE, as an
// app's backend does (apps/backends/supervised.ts): a shell that waits for a line on its stdin, sent once the stream is
// attached, then runs the program in its place, its stdin /dev/null. Once it has ended the supervisor forgets it
// (`collect`).
//
//     SupervisorJobs(sup)               the jobs of supervisor `sup` (the home's)
//     run(argv, {wait, env?, cwd?})     -> {code, stdout, stderr, timedOut}: run to its end, `wait` seconds at most
//                                       (then killed: `timedOut`); `env` whole (none: the platform's), `cwd` (none:
//                                       the platform's); a program not on the PATH: an Error, code "ENOENT"
//     stream(argv, {wait, env?, cwd?})  -> {stdout, done}: the same, its stdout read as it prints (`stdout`, ending
//                                       with it: read it, or the program waits to print), `done` how it ended {code,
//                                       stderr, timedOut}
//     talk(argv, {wait, env?, cwd?})    -> {io, done, stop}: the same, talked with -- its gate (TALK_GATE) keeping its
//                                       stdin, so the stream is both ways: what is written to `io` goes to its stdin,
//                                       what it prints comes from `io`; `stop()` kills it at once (step 33: a
//                                       lighthouse_exec program, agents/exec.ts)
//     NO_JOBS                           a platform under no supervisor (one started on its own): every job refused,
//                                       NO_SUPERVISOR -- it runs no program itself
//     jobsOf(sup)                       the one or the other
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PassThrough, type Duplex, type Readable } from "node:stream";
import {
  NO_SUPERVISOR,
  type JobEnd,
  type JobOptions,
  type Jobs,
  type Ran,
  type SupervisorCalls,
  type Talk,
} from "../../interfaces/services.ts";

/** The gate a job starts behind (module doc): its first line read, then the program run in its place, its stdin none.
 * (Its stdin closed with no line: 125, the program never run.) */
export const GATE = ["/bin/sh", "-c", 'IFS= read -r _ || exit 125; exec "$@" </dev/null', "lighthouse-job"];
/** A talked-with job's gate (`talk`): the same, its stdin left the stream's. */
export const TALK_GATE = ["/bin/sh", "-c", 'IFS= read -r _ || exit 125; exec "$@"', "lighthouse-job"];
/** seconds a job killed past its time is waited for to end, and its output for its stream's end once it has */
export const END_WAIT = 10;
/** where a program is looked for where the environment it is given names no PATH (as a shell's exec does) */
const DEFAULT_PATH = "/usr/bin:/bin";

/** `env` as a spec gives it: its strings alone. */
function specEnv(env: NodeJS.ProcessEnv): Record<string, string> {
  return Object.fromEntries(Object.entries(env).filter((kv): kv is [string, string] => kv[1] !== undefined));
}

/** Whether `program` is there to run with `env`'s PATH (a path: that file, executable) -- else an Error as Node's
 * spawn says it, code ENOENT. */
export function found(program: string, env: NodeJS.ProcessEnv): void {
  const runs = (p: string) => {
    try {
      fs.accessSync(p, fs.constants.X_OK);
      return fs.statSync(p).isFile();
    } catch {
      return false;
    }
  };
  const there = program.includes("/")
    ? runs(program)
    : (env.PATH ?? DEFAULT_PATH).split(path.delimiter).some((dir) => runs(path.join(dir || ".", program)));
  if (!there) throw Object.assign(new Error(`spawn ${program} ENOENT`), { code: "ENOENT", path: program });
}

export class SupervisorJobs implements Jobs {
  private sup: SupervisorCalls;

  constructor(sup: SupervisorCalls) {
    this.sup = sup;
  }

  async run(argv: readonly string[], o: JobOptions): Promise<Ran> {
    const { stdout, done } = await this.stream(argv, o);
    const said = new Promise<string>((resolve) => {
      const out: Buffer[] = [];
      stdout.on("data", (b: Buffer) => out.push(b));
      stdout.on("end", () => resolve(Buffer.concat(out).toString("utf8")));
    });
    const ended = await done;
    return { ...ended, stdout: await said };
  }

  async stream(argv: readonly string[], o: JobOptions): Promise<{ stdout: Readable; done: Promise<JobEnd> }> {
    const stdout = new PassThrough();
    const job = await this.start(argv, o, GATE, (sock) => sock.pipe(stdout));
    const done = job.done.finally(() => {
      if (!stdout.writableEnded) stdout.end();
    });
    return { stdout, done };
  }

  async talk(argv: readonly string[], o: JobOptions): Promise<Talk> {
    const job = await this.start(argv, o, TALK_GATE, () => undefined);
    return {
      io: job.sock,
      done: job.done,
      stop: () => this.sup.stop(job.name).catch(() => undefined), // (its stop signal KILL: at once)
    };
  }

  /** A job started behind `gate`, `attach` given its stream before the gate opens -> its name, its stream, and how it
   * ended (its stream closed and the job forgotten then). */
  private async start(
    argv: readonly string[],
    o: JobOptions,
    gate: readonly string[],
    attach: (sock: Duplex) => void,
  ): Promise<{ name: string; sock: Duplex; done: Promise<JobEnd> }> {
    const env = o.env ?? process.env;
    found(argv[0], env);
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-job-"));
    const errors = path.join(dir, "stderr");
    const name = `job-${randomBytes(6).toString("hex")}`;
    const forget = async () => {
      await this.sup.collect(name).catch(() => null);
      fs.rmSync(dir, { recursive: true, force: true });
    };
    try {
      await this.sup.start({
        name,
        argv: [...gate, ...argv],
        env: specEnv(env),
        cwd: o.cwd ?? process.cwd(),
        output: "stream",
        log: errors,
        restart: "never",
        stop_signal: "KILL",
        labels: { kind: "job" },
      });
    } catch (err) {
      fs.rmSync(dir, { recursive: true, force: true });
      throw err;
    }
    let sock: Duplex;
    try {
      [sock] = await this.sup.stream(name);
    } catch (err) {
      await this.sup.stop(name).catch(() => undefined);
      await this.sup.wait(name, END_WAIT).catch(() => null);
      await forget();
      throw err;
    }
    const streamEnded = new Promise<void>((resolve) => {
      sock.on("close", () => resolve());
      sock.on("error", () => resolve());
    });
    attach(sock);
    sock.write("\n"); // (the gate opened: the program runs)
    const done = (async (): Promise<JobEnd> => {
      try {
        let timedOut = false;
        let code = await this.sup.wait(name, Math.max(o.wait, 0.001));
        if (code === null) {
          timedOut = true;
          await this.sup.stop(name).catch(() => undefined); // (its stop signal KILL: at once)
          code = await this.sup.wait(name, END_WAIT).catch(() => null);
        }
        await within(streamEnded, END_WAIT); // (what it printed gone to its stream, which then closes)
        let stderr = "";
        try {
          stderr = fs.readFileSync(errors, "utf8");
        } catch {
          // (it said nothing there)
        }
        return { code: code !== null && code < 0 ? null : code, stderr, timedOut };
      } finally {
        sock.destroy();
        await forget();
      }
    })();
    return { name, sock, done };
  }
}

/** `p` waited for, `seconds` at most. */
async function within(p: Promise<void>, seconds: number): Promise<void> {
  let timer: NodeJS.Timeout | undefined;
  await Promise.race([p, new Promise<void>((ok) => (timer = setTimeout(ok, seconds * 1000)))]);
  clearTimeout(timer);
}

/** A platform's jobs where it runs under no supervisor: none -- every one refused, saying so. */
export const NO_JOBS: Jobs = {
  run: () => Promise.reject(new Error(NO_SUPERVISOR)),
  stream: () => Promise.reject(new Error(NO_SUPERVISOR)),
  talk: () => Promise.reject(new Error(NO_SUPERVISOR)),
};

/** The jobs of the home's supervisor `sup`; null (a platform started on its own), NO_JOBS. */
export function jobsOf(sup: SupervisorCalls | null): Jobs {
  return sup === null ? NO_JOBS : new SupervisorJobs(sup);
}

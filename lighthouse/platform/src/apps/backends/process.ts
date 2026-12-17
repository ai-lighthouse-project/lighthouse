// An app's backend's process as the host holds it (application_layer/server/apps/process.py, its rules) -- always a
// process of a supervisor (DESIGN.md, "Step 15b", step 5: the platform starts no process itself): the home's, which the
// platform runs under (its spec's `client: true`), or another machine's (supervised.ts's SupervisedProcess,
// on_machine.ts) -- and what it is started with. A platform running under no supervisor (one started on its own)
// starts no backend: hosted.ts refuses, saying so (interfaces/services.ts's NO_SUPERVISOR).
//
//   BackendProcess   the face the host holds: its connection (the process started, or attached to, if it isn't),
//                    a request over it, stopped for good, let go of as the platform ends
//   Log              its log, <home>/apps/<name>/log: what its process writes on stderr (the supervisor appends it)
//                    and the platform's lines about it (started, connected, ended)
//   environment()    what it is started with (below): on its own Python environment where it has one, else this
//                    Lighthouse's lighthouse_app first on its path
//   commandOf()      what is run on the home: the manifest's command, a `python` (or `python3`) in its place the
//                    interpreter of the app's own environment, else Lighthouse's -- never whatever `python` the PATH
//                    finds (macOS has none: such a backend exited 127, `exec: python: not found`)
//   Connection       (connection.ts) its stdin and stdout speaking the protocol (lighthouse_interface's protocol.py's
//                    Connection, Lighthouse's side): the app's hello read first, Lighthouse's sent after -- `refused` in it
//                    where the app speaks another major -- then requests both ways (@lighthouse/protocol's Peer, Lighthouse's
//                    ids even), each call the app makes served as it comes (its answers side by side), a request of
//                    Lighthouse's given up on after its time ("timeout", the request cancelled); the other side gone --
//                    its stream closed, the process dead -- fails every call waiting ("gone"), ends every stream,
//                    cancels every stream being answered.
//
// A handler's failure is an AppError of the status its kind says (refused 403, busy 409, not_found 404, invalid 400,
// gone 502; timeout 504), as an app in the platform's process raised one (backend.ts).
//
// The platform's environment is the web service's declaration's, without what ties it to an agent's session (in
// Python, where that rule lives: supervised.py's `web_spec`): what an app is started with is the platform's own
// environment, its name (LIGHTHOUSE_APP) and unbuffered output added, the platform's supervisor token and its word of
// Lighthouse's Python (shared/app_python.ts) left out.
import fs from "node:fs";
import path from "node:path";
import { PROTOCOL } from "@lighthouse/protocol";
import { lighthousePython, PYTHON_ENV } from "../../shared/app_python.ts";
import type { Connection } from "./connection.ts";

export const START_WAIT = 20; // seconds a started process has to say hello
export const CALL_WAIT = 300; // seconds a handler's answer is waited for (a tool call can take a while)
export const SCHEDULED_WAIT = 1800; // and a scheduled run's (a day's fetching)
export const STOP_WAIT = 5; // seconds a stopped backend has to end (waited for twice that: the supervisor's stop wait)
export const LOG_MAX = 2_000_000; // bytes of a log that rotates (`Log`'s limit) before it is rotated
export const LOG_KEEP = 3; // rotated logs kept: log.1 (the newest) to log.3
/** what a manifest's command may name Python by: run on the app's own environment's, else Lighthouse's (commandOf) */
export const PYTHONS = ["python", "python3"];
export const VERSION = PROTOCOL;
/** A failure's status, by its kind: the definition's (its `errors`: a test holds them the same), and a call's answer
 * not waited for longer. */
export const STATUS: Readonly<Record<string, number>> = {
  refused: 403,
  busy: 409,
  not_found: 404,
  gone: 502,
  invalid: 400,
  timeout: 504,
};

/** An app's log (module doc): what its process writes on stderr, and the platform's lines about it. */
export class Log {
  readonly file: string;
  readonly limit: number;
  readonly keep: number;

  constructor(file: string, limit = LOG_MAX, keep = LOG_KEEP) {
    this.file = file;
    this.limit = limit;
    this.keep = keep;
  }

  write(data: Uint8Array): void {
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      let size = -1;
      try {
        size = fs.statSync(this.file).size;
      } catch {
        // (none yet)
      }
      if (size >= 0 && size + data.length > this.limit) this.rotate();
      fs.appendFileSync(this.file, data);
    } catch {
      // a log that can't be written loses a line, nothing else
    }
  }

  say(text: string): void {
    this.write(Buffer.from(`--- lighthouse ${stamp(new Date())}: ${text}\n`, "utf8"));
  }

  private rotate(): void {
    for (let n = this.keep; n >= 1; n--) {
      const older = `${this.file}.${n}`;
      if (n === this.keep && fs.existsSync(older)) fs.rmSync(older);
      const newer = n === 1 ? this.file : `${this.file}.${n - 1}`;
      if (fs.existsSync(newer)) fs.renameSync(newer, older);
    }
  }
}

/** The local time as time.strftime('%Y-%m-%d %H:%M:%S') says it. */
function stamp(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** The interpreter of the app's own environment, if it has one (the installer's venvs.py's `python`). */
export function ownPython(folder: string): string | null {
  for (const rel of [
    ["bin", "python"],
    ["Scripts", "python.exe"],
  ]) {
    const p = path.join(folder, ".venv", ...rel);
    try {
      if (fs.statSync(p).isFile()) return p;
    } catch {
      // (not there)
    }
  }
  return null;
}

/** The manifest's command as it is run on the home (module doc): a `python` in its place the app's own environment's
 * interpreter, else Lighthouse's -- `platform`'s word of it (PYTHON_ENV, which the web service's declaration gives the
 * platform's own environment, and `environment()` leaves out of an app's: so this is the platform's, not the app's). */
export function commandOf(
  command: readonly string[],
  folder: string,
  platform: NodeJS.ProcessEnv = process.env,
): string[] {
  const cmd = [...command];
  if (cmd.length && PYTHONS.includes(cmd[0])) cmd[0] = ownPython(folder) ?? lighthousePython(platform);
  return cmd;
}

/** What an app's process is started with (module doc): in an environment of its own, nothing of Lighthouse's path (it
 * has lighthouse_app installed); on Lighthouse's Python, this Lighthouse's lighthouse_app (`sdk`: null, a wheel's, installed
 * beside it) first on its path. */
export function environment(
  name: string,
  folder: string,
  sdk: string | null,
  base: NodeJS.ProcessEnv = process.env,
): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = { ...base, LIGHTHOUSE_APP: name, PYTHONUNBUFFERED: "1" };
  env[PLATFORM_PID_ENV] = String(process.pid); // (the platform's process: a supervisor's backend's parent is no platform)
  delete env[PYTHON_ENV]; // (the platform's own word, not its apps')
  for (const own of SUPERVISOR_OWN) delete env[own]; // (the platform's supervisor token is its own: an app's, its)
  const own = ownPython(folder);
  if (own !== null) {
    delete env.PYTHONPATH;
    delete env.PYTHONHOME;
    env.VIRTUAL_ENV = path.dirname(path.dirname(own));
    env.PATH = [path.dirname(own), env.PATH ?? ""].join(path.delimiter);
  } else env.PYTHONPATH = [sdk ?? "", env.PYTHONPATH ?? ""].filter((p) => p).join(path.delimiter);
  return env;
}

/** The platform's process, as it tells an app's backend in its environment (and, 1.6, its hello's `pid`, which a
 * backend reattached after the platform started again takes): @lighthouse/app's PLATFORM_PID_ENV. */
export const PLATFORM_PID_ENV = "LIGHTHOUSE_PLATFORM_PID";

/** What the supervisor tells a process it runs (lighthouse/core/clients/supervisor.py's OWN): the platform's, never
 * handed on to an app -- a backend asking `processes` is given its own by the supervisor. */
export const SUPERVISOR_OWN = ["LIGHTHOUSE_SUPERVISOR", "LIGHTHOUSE_SUPERVISOR_TOKEN", "LIGHTHOUSE_SUPERVISOR_PID"];

/** An app's backend's process as the host holds it: a supervisor's (supervised.ts's SupervisedProcess). */
export interface BackendProcess {
  readonly name: string;
  readonly log: Log;
  label: string;
  conn: Connection | null;
  readonly up: (() => void)[];
  readonly pid: number | null;
  /** its connection, the process started (or attached to) if it isn't: "gone", "refused" */
  connection(wait?: number): Promise<Connection>;
  request(
    handler: string,
    args: Record<string, unknown>,
    timeout?: number | null,
    signal?: AbortSignal, // (2026-12-10: aborted, the request cancelled -- connection.ts's `request`)
  ): Promise<{ value: unknown } | { id: number; stream: AsyncIterable<unknown> & { close(): void } }>;
  /** stopped for good */
  stop(): Promise<void>;
  /** let go of, the platform ending: its process runs on, to be attached again by the next platform */
  detach(): Promise<void>;
}

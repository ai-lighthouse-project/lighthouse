// The sandbox a lighthouse_exec program runs in (DESIGN.md, "Step 33", section 4): Lighthouse's Python, isolated, the
// standard library alone (-I -S -B), able to read only its interpreter and the program's library (exec/lighthouse.py) and
// to write only its own folder, with no network and no new process -- its one way out the pipe exec.ts gives it.
//
//     macOS    sandbox-exec with a profile of its own (`seatbelt`): deny by default, the system's frameworks
//              (system.sb), its interpreter's prefix (and Homebrew's libraries, which its modules link), the library,
//              its folder; no network, no fork, an exec only of its interpreter's own (a framework build's
//              bin/python3.x starts its Python.app in its place)
//     Linux    bwrap (`bubblewrap`): every namespace new (no network), /usr and the system's libraries and its
//              interpreter's prefix read-only, the library read-only at LIB_AT (not at its own path, whose folders
//              above -- a checkout in the user's home -- would show), its folder its own; the filter that refuses a
//              new process is the library's, put on before the program's first line (lighthouse.py's `_no_processes`)
//
// `made()` says, once, whether this machine can make one -- asking, as jobs of the supervisor (the one way the platform
// runs a program: connections/services/jobs.ts), Lighthouse's Python where it is and the sandbox to make an empty one --
// what it runs on (`Made`), else why not (`Refused`): a lighthouse_exec call then refused saying so, never run without one.
// `command` says how a program is started in one; exec.ts starts it, as a job.
import fs from "node:fs";
import path from "node:path";
import { NO_SUPERVISOR, type Jobs, type Ran } from "../interfaces/services.ts";
import { lighthousePython, PYTHON_ENV } from "../shared/app_python.ts";

/** Lighthouse's Python as a sandbox runs it: its executable (links resolved) and its prefix (sys.base_prefix's). */
export interface Python {
  executable: string;
  prefix: string;
}
export interface Made {
  kind: "seatbelt" | "bwrap";
  python: Python;
}
export interface Refused {
  why: string;
}
/** How a program is started in a sandbox: its command, and the environment it is started in. */
export interface Command {
  argv: string[];
  env: NodeJS.ProcessEnv;
}

/** Python's flags: isolated (no user site, no PYTHON* variables), no site-packages, no .pyc written, UTF-8. */
export const FLAGS = ["-I", "-S", "-B", "-X", "utf8"];
/** The oldest Python a program runs on (the library's and the watcher's: exec/lighthouse.py, exec/watch.py). Lighthouse's own
 * (`lighthouse start` names it: LIGHTHOUSE_PLATFORM_PYTHON) is newer (pyproject.toml's requires-python); this is for a
 * platform started without it, on the python3 the PATH finds -- macOS's own is 3.9. */
export const OLDEST: readonly [number, number] = [3, 9];
/** Homebrew's libraries, which a Homebrew Python's own modules link (sqlite3, ssl, ...): read, where it is one. */
const BREWS = ["/opt/homebrew", "/usr/local"];
/** Where a Linux sandbox has the library (exec/). */
export const LIB_AT = "/lighthouse-exec";
/** The system's folders a Linux sandbox has, read-only: each a folder, or a link (merged /usr) made again inside. */
const SYSTEM = ["/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32"];

/** bwrap where the PATH finds it (the watcher starts it by its path), else its name. */
function bwrapPath(): string {
  for (const dir of (process.env.PATH ?? "/usr/bin:/bin").split(path.delimiter)) {
    const at = path.join(dir || ".", "bwrap");
    if (fs.existsSync(at)) return at;
  }
  return "bwrap";
}

/** A path as a seatbelt profile's string. */
const quoted = (p: string): string => JSON.stringify(p);

/** Each folder above `p`, to `/`: what resolving `p` stats. */
function above(p: string): string[] {
  const out: string[] = [];
  for (let at = path.dirname(p); ; at = path.dirname(at)) {
    out.push(at);
    if (at === path.dirname(at)) return out;
  }
}

/** The macOS profile for a program whose interpreter is `py`, library in `lib`, folder `folder`. */
export function seatbelt(py: Python, lib: string, folder: string): string {
  const brew = BREWS.filter((b) => py.prefix.startsWith(b + "/")).flatMap((b) => [`${b}/Cellar`, `${b}/opt`]);
  const reads = [py.prefix, lib, folder, ...brew];
  const stats = [...new Set(reads.flatMap(above))];
  return [
    "(version 1)",
    "(deny default)",
    '(import "system.sb")',
    `(allow process-exec (subpath ${quoted(py.prefix)}))`,
    `(allow file-read* ${reads.map((r) => `(subpath ${quoted(r)})`).join(" ")})`,
    `(allow file-read-metadata ${stats.map((s) => `(literal ${quoted(s)})`).join(" ")})`,
    `(allow file-write* (subpath ${quoted(folder)}))`,
  ].join("\n");
}

/** bwrap's arguments for a program whose interpreter is `py`, library in `lib`, folder `folder` (before the
 * interpreter's own). */
export function bwrapArgs(py: Python, lib: string, folder: string): string[] {
  const args = ["--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--ro-bind", "/usr", "/usr"];
  for (const p of SYSTEM) {
    let st: fs.Stats;
    try {
      st = fs.lstatSync(p);
    } catch {
      continue;
    }
    if (st.isSymbolicLink()) args.push("--symlink", fs.readlinkSync(p), p);
    else if (st.isDirectory()) args.push("--ro-bind", p, p);
  }
  args.push("--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache");
  if (!py.prefix.startsWith("/usr/")) args.push("--ro-bind", py.prefix, py.prefix);
  args.push("--ro-bind", lib, LIB_AT, "--bind", folder, folder, "--proc", "/proc", "--dev", "/dev");
  args.push("--chdir", folder, "--setenv", "HOME", folder, "--setenv", "TMPDIR", folder, "--setenv", "LANG", "C.UTF-8");
  return args;
}

export class Sandboxes {
  private readonly jobs: Jobs | null;
  private readonly python: string;
  private readonly os: NodeJS.Platform;
  private found: Promise<Made | Refused> | null = null;

  /** `jobs`: the supervisor's (none: no program runs); `python`: Lighthouse's (LIGHTHOUSE_PLATFORM_PYTHON, else python3);
   * `os`: this machine's. */
  constructor(o: { jobs?: Jobs | null; python?: string; os?: NodeJS.Platform } = {}) {
    this.jobs = o.jobs ?? null;
    this.python = o.python ?? lighthousePython();
    this.os = o.os ?? process.platform;
  }

  /** `argv` run as a job, `wait` seconds at most -> how it ended (code null, its words in `stderr`: it did not run). */
  private async ran(argv: string[]): Promise<Ran> {
    try {
      return await (this.jobs as Jobs).run(argv, { wait: 30 });
    } catch (err) {
      const e = err as { code?: string; message?: string };
      return { code: null, stdout: "", stderr: e.code === "ENOENT" ? "ENOENT" : String(e.message), timedOut: false };
    }
  }

  /** Whether this machine can make a sandbox, and with what (asked once). */
  made(): Promise<Made | Refused> {
    this.found ??= this.find();
    return this.found;
  }

  private async find(): Promise<Made | Refused> {
    const kind = this.os === "darwin" ? "seatbelt" : this.os === "linux" ? "bwrap" : null;
    if (kind === null) return { why: `no sandbox for a program on ${this.os}: only macOS and Linux have one` };
    if (this.jobs === null) return { why: NO_SUPERVISOR };
    const said = await this.ran([
      this.python,
      ...FLAGS,
      "-c",
      "import json,os,sys;print(json.dumps([os.path.realpath(sys.executable),os.path.realpath(sys.base_prefix)," +
        `sys.version_info>=(${OLDEST.join(",")}),sys.version.split()[0]]))`,
    ]);
    let py: [string, string, boolean, string];
    try {
      py = JSON.parse(said.stdout.trim()) as [string, string, boolean, string];
    } catch {
      return { why: `Lighthouse's Python (${this.python}) did not answer: ${said.stderr.trim() || "no output"}` };
    }
    if (!py[2])
      return {
        why:
          `Lighthouse's Python (${this.python}) is ${py[3]}, and a program needs ${OLDEST.join(".")} or newer: ` +
          `start the platform with \`lighthouse start\`, or set ${PYTHON_ENV} to a newer Python`,
      };
    const python = { executable: py[0], prefix: py[1] };
    const tried =
      kind === "seatbelt"
        ? await this.ran(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"])
        : await this.ran(["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/", "true"]);
    if (tried.code === 0) return { kind, python };
    const words = tried.stderr.trim() || "it failed";
    return kind === "seatbelt"
      ? { why: `sandbox-exec could not make a sandbox here: ${words}` }
      : words === "ENOENT"
        ? { why: "bubblewrap (bwrap) is not installed on this machine: install it to run programs" }
        : { why: `bubblewrap (bwrap) could not make a sandbox here: ${words}` };
  }

  /** How to start the library `lib` (exec/lighthouse.py) in a sandbox `made`, its folder `folder`. */
  command(made: Made, lib: string, folder: string): Command {
    const libDir = path.dirname(lib);
    if (made.kind === "seatbelt")
      return {
        argv: [
          "/usr/bin/sandbox-exec",
          "-p",
          seatbelt(made.python, libDir, folder),
          made.python.executable,
          ...FLAGS,
          lib,
        ],
        env: { HOME: folder, TMPDIR: folder, LANG: "C.UTF-8", PATH: "/usr/bin:/bin" },
      };
    return {
      argv: [
        bwrapPath(),
        ...bwrapArgs(made.python, libDir, folder),
        "--",
        made.python.executable,
        ...FLAGS,
        path.posix.join(LIB_AT, path.basename(lib)),
      ],
      env: { PATH: process.env.PATH ?? "/usr/bin:/bin" },
    };
  }
}

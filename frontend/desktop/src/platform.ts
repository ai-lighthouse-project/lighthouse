// Finding the platform the app shows, or starting it (frontend/desktop/DESIGN.md, "The app"): the way `galaxia --open`
// does it on the home, serving the page on port 4200, or, if a platform of the same home is there already, opening
// that one (application_layer/server/__main__.py: `_serves_this_home`, its /api/home). Plain Node, no Electron, so
// it is tested on its own (test/platform.test.ts).
import { spawn, spawnSync } from "node:child_process";
import { accessSync, constants, lstatSync, mkdirSync, openSync, readFileSync } from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

export const DEFAULT_PORT = 4200;
export const START_WAIT = 120_000; // ms: a checkout's platform builds its page first (build.mjs --ensure)

/** Lighthouse's home: the one given, else GALAXIA_HOME (or LIGHTHOUSE_HOME, its name since the rename to Lighthouse), else
 * ~/.galaxia where that is a folder of its own (the user's from before the rename), else ~/.lighthouse -- made absolute
 * as galaxia/core/home.py makes it (its `own_folder`), `~` the environment's HOME (else this process's home). */
export function homeOf(env: NodeJS.ProcessEnv, given?: string): string {
  const user = env.HOME || os.homedir();
  const raw = given || env.GALAXIA_HOME || env.LIGHTHOUSE_HOME || ownFolder(".galaxia", ".lighthouse", user);
  return path.resolve(raw.replace(/^~(?=$|\/)/, user));
}

/** `~/<before>` where a folder of that name is there, of its own (not a link), else `~/<now>` (core/home.py's
 * `own_folder`). */
export function ownFolder(before: string, now: string, user: string = os.homedir()): string {
  const old = path.join(user, before);
  try {
    if (lstatSync(old).isDirectory()) return old;
  } catch {
    // none there: its name now
  }
  return path.join(user, now);
}

export function urlOf(port: number): string {
  return `http://127.0.0.1:${port}/`;
}

export type Found =
  | { kind: "ours"; url: string } // a platform of this home
  | { kind: "none" } // nothing listens there
  | { kind: "other"; what: string }; // something else: another home's platform, or another program

/** What is on `port`: this home's platform, nothing, or something else. */
export function probe(port: number, home: string, timeoutMs = 5000): Promise<Found> {
  return new Promise((resolve) => {
    const req = http.get(`${urlOf(port)}api/home`, { timeout: timeoutMs }, (res) => {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", (chunk: string) => (body += chunk));
      res.on("end", () => {
        let other: unknown;
        try {
          other = (JSON.parse(body) as { home?: unknown }).home;
        } catch {
          return resolve({ kind: "other", what: "another program" });
        }
        if (res.statusCode === 200 && other === home) return resolve({ kind: "ours", url: urlOf(port) });
        resolve({
          kind: "other",
          what: typeof other === "string" ? `the platform of another home (${other})` : "another program",
        });
      });
    });
    req.on("timeout", () => req.destroy(new Error("timed out")));
    req.on("error", (err: NodeJS.ErrnoException) =>
      resolve(
        err.code === "ECONNREFUSED"
          ? { kind: "none" }
          : { kind: "other", what: `something that did not answer (${err.message})` },
      ),
    );
  });
}

/** `galaxia`, the platform's command, on the PATH of `env`, or null. */
export function findGalaxia(env: NodeJS.ProcessEnv): string | null {
  for (const dir of (env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    const candidate = path.join(dir, "galaxia");
    try {
      accessSync(candidate, constants.X_OK);
      return candidate;
    } catch {
      // not here
    }
  }
  return null;
}

/** The environment of the user's login shell -- an app opened from the Finder or the Dock gets almost none of it (no
 * PATH to `galaxia`, none of the API keys the actors need) -- else `fallback`. */
export function loginEnv(fallback: NodeJS.ProcessEnv, shell = process.env.SHELL || "/bin/zsh"): NodeJS.ProcessEnv {
  const mark = "__ag_desktop_env__";
  const out = spawnSync(shell, ["-ilc", `printf ${mark}; env -0; printf ${mark}`], {
    encoding: "utf8",
    timeout: 10_000,
    stdio: ["ignore", "pipe", "ignore"],
  });
  const parts = (out.stdout || "").split(mark);
  if (out.status !== 0 || parts.length < 3) return fallback;
  const env: NodeJS.ProcessEnv = {};
  for (const line of parts[1].split("\0")) {
    const eq = line.indexOf("=");
    if (eq > 0) env[line.slice(0, eq)] = line.slice(eq + 1);
  }
  return env;
}

export type Started = { pid: number; log: string; exited: Promise<number | null> };

/** `lighthouse start --no-open` on `home`, at `port`, started on its own: the home's supervisor runs the platform, which runs
 * on after the app quits, as it does after the browser tab closes (frontend/desktop/DESIGN.md, "Decisions"); the command
 * itself returns once the platform answers. What it says goes to <home>/logs/desktop.log (Lighthouse's home:
 * galaxia/platform/src/shared/home_folder.ts). */
export function startPlatform(galaxia: string, home: string, port: number, env: NodeJS.ProcessEnv): Started {
  const logs = path.join(home, "logs");
  mkdirSync(logs, { recursive: true });
  const log = path.join(logs, "desktop.log");
  const fd = openSync(log, "a");
  const child = spawn(galaxia, ["start", "--no-open", "--port", String(port)], {
    env: { ...env, GALAXIA_HOME: home },
    cwd: os.homedir(),
    detached: true,
    stdio: ["ignore", fd, fd],
  });
  const exited = new Promise<number | null>((resolve) => {
    child.on("exit", (code) => resolve(code));
    child.on("error", () => resolve(-1));
  });
  child.unref();
  return { pid: child.pid ?? -1, log, exited };
}

/** The last lines of a log, to show why a start failed. */
export function tail(file: string, lines = 12): string {
  try {
    return readFileSync(file, "utf8").trimEnd().split("\n").slice(-lines).join("\n");
  } catch {
    return "";
  }
}

/** Waits until `port` has this home's platform: its address; an Error if the start ended first, or took too long. */
export async function waitFor(port: number, home: string, started: Started, timeoutMs = START_WAIT): Promise<string> {
  let ended: number | null | undefined;
  void started.exited.then((code) => (ended = code));
  const until = Date.now() + timeoutMs;
  while (Date.now() < until) {
    const found = await probe(port, home, 2000);
    if (found.kind === "ours") return found.url;
    if (ended !== undefined) {
      // `lighthouse start` returns once the platform answers (the supervisor runs it): looked at once more
      const again = ended === 0 ? await probe(port, home, 2000) : found;
      if (again.kind === "ours") return again.url;
      throw new Error(`galaxia stopped (exit ${ended}):\n${tail(started.log)}`);
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`galaxia did not answer in ${Math.round(timeoutMs / 1000)} s:\n${tail(started.log)}`);
}

/** The platform to show: the home's own on `port` if it runs, else one started there. `env`: what to start it with. */
export async function connect(home: string, port: number, env: () => NodeJS.ProcessEnv): Promise<string> {
  const found = await probe(port, home);
  if (found.kind === "ours") return found.url;
  if (found.kind === "other")
    throw new Error(`Port ${port} is taken by ${found.what}, so this home's platform can't start there.`);
  const startEnv = env();
  const galaxia = findGalaxia(startEnv);
  if (!galaxia)
    throw new Error("Couldn't find galaxia on your shell's PATH. Install Lighthouse (its README, \"Develop\").");
  return waitFor(port, home, startPlatform(galaxia, home, port, startEnv));
}

// Each Playwright worker's own platform (DESIGN.md, "Browser tests in parallel"): started as the worker starts -- on a
// fresh home of its own, built in a temporary folder, at ports of its own (the page's any free one, each app's the
// system's: app_ports.json), its clock held at the tests' (home.NOW) -- and stopped with it. So workers run side by
// side and what one worker's tests change (panes, settings, tasks, apps opened) never reaches another's; within a
// worker the tests go one at a time on its home, as every test did on the run's one home before.
//
// Four kinds of home, one per kind of project (playwright.config.ts's `homeKind`):
//   host       the host's own tests: tests/web_home.py's home, the test apps installed (tests/apps/)
//   bare       no app at all (LIGHTHOUSE_APPS_PATH empty): no-apps.spec
//   platform   Beacon installed (tests/platform_apps/), the screen's first party apps found where they are
//              (tests/first_party_apps/): platform-*.spec
//   fresh      a home as a first run finds it: no group, no actor, no model set: fresh-*.spec
//
// The server under test: the platform (lighthouse/platform/dist/platform.mjs, on this Node), the one `lighthouse start` runs
// -- or the command LIGHTHOUSE_TEST_SERVER names.
// Each platform's output goes to <the project's output folder>/platform-w<worker>.log.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export type HomeKind = "host" | "bare" | "platform" | "fresh";

export const ROOT = path.resolve(import.meta.dirname, "../../..");
const FIRST_PARTY = path.join(ROOT, "tests", "first_party_apps");
/** The TypeScript platform's bundle (lighthouse/platform/build.mjs builds it). */
export const TS_PLATFORM = path.join(ROOT, "lighthouse", "platform", "dist", "platform.mjs");
const START_WAIT = 150_000; // ms a platform has to answer (a loaded machine's)
const STOP_WAIT = 60_000; // and to stop, its apps with it, before it is killed: longer than serve.py's own 45 s

/** What would tie a test's platform to the session it was started from (an agent's shell: the live platform's
 * sockets, its supervisor, its agent): never passed on. */
const NOT_PASSED = [
  "LIGHTHOUSE_HOME",
  "LIGHTHOUSE_LOG_SOCKET",
  "LIGHTHOUSE_CONTEXT_SOCKET",
  "LIGHTHOUSE_AGENT",
  "LIGHTHOUSE_PLATFORM",
  "LIGHTHOUSE_SUPERVISOR",
  "LIGHTHOUSE_SUPERVISOR_TOKEN",
  "ANTHROPIC_BASE_URL",
  "CLAUDE_CODE_SESSION_ID",
  "CODEX_THREAD_ID",
];

/** Shell words for a path (LIGHTHOUSE_TEST_SERVER is split as a shell splits it). */
const quoted = (s: string) => (/^[\w@%+=:,./-]+$/.test(s) ? s : `'${s.replace(/'/g, `'\\''`)}'`);

/** The command that starts the platform under test (module doc), as shell words. */
export function platformCommand(): string {
  return process.env.LIGHTHOUSE_TEST_SERVER?.trim() || `${quoted(process.execPath)} ${quoted(TS_PLATFORM)}`;
}

/** How a home of `kind` is served: serve.py's arguments (or web_home.py's) and what its environment adds. */
function served(kind: HomeKind): { args: string[]; env: Record<string, string> } {
  const serve = ["-m", "lighthouse.testing.serve", "--port", "0"];
  switch (kind) {
    case "host":
      return { args: ["tests/web_home.py", "--serve", "0"], env: {} };
    case "bare":
      return { args: serve, env: { LIGHTHOUSE_APPS_PATH: "" } };
    case "platform":
      return {
        args: [...serve, "--app", "tests/platform_apps/beacon"],
        env: { LIGHTHOUSE_APPS_PATH: FIRST_PARTY, LIGHTHOUSE_FIRST_PARTY_APPS: FIRST_PARTY },
      };
    case "fresh":
      return { args: [...serve, "--empty"], env: { LIGHTHOUSE_APPS_PATH: "" } };
  }
}

export type Platform = { url: string; stop: () => Promise<void> };

/** A platform on a fresh home of `kind`, answering at its `url`; `stop()` stops it and removes its home. Its output
 * written to `log`. */
export async function startPlatform(kind: HomeKind, log: string): Promise<Platform> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-e2e-worker-"));
  const ready = path.join(dir, "address");
  const { args, env: added } = served(kind);
  const env: Record<string, string | undefined> = { ...process.env };
  for (const name of NOT_PASSED) delete env[name];
  env.LIGHTHOUSE_TEST_SERVER = platformCommand();
  // (LIGHTHOUSE_SERVE_SAY_LOGS: its home's logs said on its output as it ends -- the worker's log, which the selection shows
  // for a worker with a failure: serve.py's doc. LIGHTHOUSE_SERVE_TEST_CONTROL: the platform's control routes on -- the
  // helpers' /_test/attach, task-home.ts's -- which it answers on a test home alone: serve.py's GX_TESTING)
  Object.assign(
    env,
    {
      PYTHONPATH: ROOT,
      LIGHTHOUSE_APPS_INDEX: "",
      LIGHTHOUSE_SERVE_SAY_LOGS: "1",
      LIGHTHOUSE_SERVE_TEST_CONTROL: "1",
      GX_TESTING: "1",
    },
    added,
  );
  fs.mkdirSync(path.dirname(log), { recursive: true });
  const out = fs.openSync(log, "w");
  const python = process.env.LIGHTHOUSE_PYTHON || "python3";
  // its standard input a pipe of this worker's: closed -- by stop(), or by this process's end, however it ends --
  // the platform stops (--watch-stdin)
  const child = spawn(python, [...args, "--ready-file", ready, "--watch-stdin"], {
    cwd: ROOT,
    env,
    stdio: ["pipe", out, out],
  });
  fs.closeSync(out);
  let exited: string | null = null;
  const gone = new Promise<void>((done) =>
    child.on("exit", (code, signal) => {
      exited = signal ? `signal ${signal}` : `exit ${code}`;
      done();
    }),
  );
  child.on("error", (err) => (exited = String(err)));
  const stop = async () => {
    if (exited === null) {
      child.stdin?.end();
      const killed = setTimeout(() => child.kill("SIGKILL"), STOP_WAIT);
      await gone;
      clearTimeout(killed);
    }
    fs.rmSync(dir, { recursive: true, force: true });
  };
  const end = Date.now() + START_WAIT;
  for (;;) {
    try {
      const url = fs.readFileSync(ready, "utf8").trim().replace(/\/$/, "");
      if (url) return { url, stop };
    } catch {
      // (not yet)
    }
    if (exited !== null || Date.now() > end) {
      const why = exited !== null ? `ended (${exited})` : `did not answer in ${START_WAIT / 1000} s`;
      await stop();
      const tail = fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").slice(-30).join("\n") : "";
      throw new Error(`the ${kind} platform (${python} ${args.join(" ")}) ${why}; its output, ${log}:\n${tail}`);
    }
    await new Promise((ok) => setTimeout(ok, 50));
  }
}

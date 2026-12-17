// The platform tests' database service (DESIGN.md, step 38.3): lighthouse.db is read and written through the home's
// database service (shared/store.ts's Opener), and the tests' homes are throwaway folders of the temporary folder with
// no services of their own -- so one service is started for the test run, serving every database under the temporary
// folder (lighthouse/core/db/server.py's `main`, as the Python suite's tests/_suite_home/db.py starts one), and
// LIGHTHOUSE_DB_SOCKET names it for this process and every one it starts -- unless a suite's already does (the test
// runner's own, inherited by each test file's process). It ends with the process that started it.
//
// Imported by `pnpm test` before every test file (package.json's --import) and by the tests that make a store: `open`.
//
// Its Python: LIGHTHOUSE_TEST_PYTHON (tests/test_platform_ts.py's), else LIGHTHOUSE_PYTHON (the Python the test selection runs
// the node steps with: tests/selection/runners.py), else the checkout's own .venv, else `python3` -- which may be too
// old to run Lighthouse (a Mac's /usr/bin/python3 is 3.9): its error, if it ends before answering, is said whole.
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { ENV, serviceOpener } from "../src/connections/services/db_client.ts";

const ROOT = path.resolve(import.meta.dirname, "..", "..", "..");
const VENV = path.join(ROOT, ".venv", "bin", "python");
/** The Python the service runs on (module doc). */
export const python =
  process.env.LIGHTHOUSE_TEST_PYTHON || process.env.LIGHTHOUSE_PYTHON || (fs.existsSync(VENV) ? VENV : "python3");
const PREFIX = "lighthouse-tests-db-";

async function answers(sock: string, ms: number, ended: () => boolean = () => false): Promise<boolean> {
  const end = Date.now() + ms;
  for (;;) {
    if (ended()) return false;
    const ok = await new Promise<boolean>((res) => {
      const s = net.createConnection(sock);
      s.on("connect", () => {
        s.destroy();
        res(true);
      });
      s.on("error", () => res(false));
    });
    if (ok) return true;
    if (Date.now() > end) return false;
    await new Promise((r) => setTimeout(r, 25));
  }
}

async function ensure(): Promise<string> {
  const named = (process.env[ENV] || "").trim();
  if (named && path.basename(path.dirname(named)).startsWith(PREFIX) && (await answers(named, 300))) return named;
  let folder = fs.mkdtempSync(path.join(os.tmpdir(), PREFIX));
  let sock = path.join(folder, "db.sock");
  if (Buffer.byteLength(sock) > 100) {
    fs.rmSync(folder, { recursive: true, force: true });
    folder = fs.mkdtempSync(path.join("/tmp", PREFIX));
    sock = path.join(folder, "db.sock");
  }
  const env: NodeJS.ProcessEnv = {};
  for (const [k, v] of Object.entries(process.env))
    if (!k.startsWith("LIGHTHOUSE_") && !k.startsWith("AG_") && k !== "PYTHONPATH") env[k] = v;
  env.PYTHONPATH = ROOT;
  const root = fs.realpathSync(os.tmpdir());
  const args = [
    "-P",
    "-m",
    "lighthouse.core.db.server",
    "--root",
    root,
    "--socket",
    sock,
    "--parent",
    String(process.pid),
  ];
  // its errors kept in its folder, said if it ends before it answers
  const said = path.join(folder, "service.err");
  const err = fs.openSync(said, "w");
  const p = spawn(python, args, { cwd: ROOT, env, stdio: ["ignore", "ignore", err] });
  fs.closeSync(err);
  p.unref();
  let ended: string | null = null;
  p.on("exit", (code, signal) => (ended = signal ? `signal ${signal}` : `exit ${code}`));
  p.on("error", (e) => (ended = String(e)));
  process.on("exit", () => {
    try {
      p.kill("SIGTERM");
    } catch {
      // (gone already)
    }
    fs.rmSync(folder, { recursive: true, force: true });
  });
  if (!(await answers(sock, 15_000, () => ended !== null))) {
    let text = "";
    try {
      text = fs.readFileSync(said, "utf8").trim().split("\n").slice(-20).join("\n");
    } catch {
      // (its folder gone)
    }
    throw new Error(
      `tests: the database service did not start (${sock}): ${python} ${ended ? `ended (${ended})` : "did not answer in 15 s"}` +
        (text ? `; it said:\n${text}` : ""),
    );
  }
  process.env[ENV] = sock;
  return sock;
}

/** The suite's service's socket, once it answers. */
export const socket = await ensure();

/** The store's Opener for the tests' stores: sessions of the suite's service. */
export const open = serviceOpener;

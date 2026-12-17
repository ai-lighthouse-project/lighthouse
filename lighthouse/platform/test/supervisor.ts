// A real supervisor for the platform's tests (lighthouse/core/supervisor/supervisor.py, the standard library alone): run
// as `python -I -S supervisor.py --home <a home of its own> --watch-stdin`, as lighthouse/testing's Platform runs one, its
// socket and its owner's token read from that home -- the platform runs a program, or an app's backend, as its
// supervisor's process alone (DESIGN.md, "Step 15b", step 5), so a test of one gives it this. --watch-stdin: it ends,
// and all it runs, once its stdin closes (`stop`, or the test's process gone).
//
//     startSupervisor(prefix?)   -> {home, at, client, jobs, stop}: its home (a new folder of the temporary folder's,
//                                   removed by `stop`), where it is (SupervisorAt), a client of it, its jobs
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { SupervisorJobs } from "../src/connections/services/jobs.ts";
import { Supervisor, type SupervisorAt } from "../src/connections/services/supervisor.ts";

const ROOT = path.resolve(import.meta.dirname, "../../..");
const SCRIPT = path.join(ROOT, "lighthouse/core/supervisor/supervisor.py");
const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());

export interface TestSupervisor {
  home: string;
  at: SupervisorAt;
  client: Supervisor;
  jobs: SupervisorJobs;
  stop(): void;
}

/** A supervisor started on a home of its own (module doc), once it serves. */
export async function startSupervisor(prefix = "gx-sup-"): Promise<TestSupervisor> {
  const home = fs.mkdtempSync(path.join(TMP, prefix));
  const sup = spawn(
    process.env.LIGHTHOUSE_TEST_PYTHON || process.env.LIGHTHOUSE_PYTHON || "python3", // (the run's: db_service.ts's)
    ["-I", "-S", SCRIPT, "--home", home, "--watch-stdin"],
    {
      stdio: ["pipe", "ignore", "inherit"],
    },
  );
  const pidFile = path.join(home, "run", "supervisor.pid");
  // its start waited for (60 s at most: a loaded machine's; as soon as it is), or its end said
  let ended: string | null = null;
  sup.on("exit", (code, signal) => (ended = signal ? `signal ${signal}` : `exit ${code}`));
  const end = Date.now() + 60_000;
  while (!fs.existsSync(pidFile) && ended === null && Date.now() < end) await new Promise((ok) => setTimeout(ok, 50));
  if (!fs.existsSync(pidFile))
    throw new Error(`the test's supervisor did not start (${ended ? `it ended: ${ended}` : "no pid file in 60 s"})`);
  const said = JSON.parse(fs.readFileSync(pidFile, "utf8")) as { socket: string };
  const at = { socket: said.socket, token: fs.readFileSync(path.join(home, "run", "supervisor.token"), "utf8").trim() };
  const client = new Supervisor(at);
  return {
    home,
    at,
    client,
    jobs: new SupervisorJobs(client),
    stop: () => {
      client.close();
      sup.stdin?.end(); // (--watch-stdin: it ends, and everything it ran)
      fs.rmSync(home, { recursive: true, force: true });
    },
  };
}

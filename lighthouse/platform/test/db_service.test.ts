// The tests' database service (db_service.ts): started on the Python the run names -- LIGHTHOUSE_PYTHON, the one the test
// selection runs the node steps with -- not on the checkout's .venv or `python3`, which a worktree may not have or may be
// too old to run Lighthouse (a Mac's /usr/bin/python3 is 3.9); and one that ends before it answers said at once, with
// what it said, not after the 15 s wait as "did not start".
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { python } from "./db_service.ts";

const PLATFORM = path.resolve(import.meta.dirname, "..");

/** A node process that imports db_service.ts as a test file's does, in an environment naming no service yet and
 * `LIGHTHOUSE_PYTHON` as given -> (its exit status, what it said, how long it took). */
function started(lighthousePython: string): { status: number | null; said: string; ms: number } {
  const env: NodeJS.ProcessEnv = { ...process.env, LIGHTHOUSE_PYTHON: lighthousePython };
  delete env.LIGHTHOUSE_DB_SOCKET;
  delete env.LIGHTHOUSE_TEST_PYTHON;
  const at = Date.now();
  const run = spawnSync(
    process.execPath,
    ["--experimental-strip-types", "--no-warnings", "--import", "./test/db_service.ts", "-e", "process.exit(0)"],
    { cwd: PLATFORM, env, encoding: "utf8", timeout: 60_000 },
  );
  return { status: run.status, said: `${run.stdout}${run.stderr}`, ms: Date.now() - at };
}

describe("the tests' database service", () => {
  test("is started on LIGHTHOUSE_PYTHON, the Python the run names", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-dbpy-"));
    try {
      const used = path.join(dir, "used");
      const wrapper = path.join(dir, "python");
      // (the real Python, run through a script that says it was)
      fs.writeFileSync(wrapper, `#!/bin/sh\necho "$@" >> '${used}'\nexec '${python}' "$@"\n`, { mode: 0o755 });
      const got = started(wrapper);
      assert.equal(got.status, 0, got.said);
      assert.match(fs.readFileSync(used, "utf8"), /lighthouse\.core\.db\.server/);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  test("one that ends before it answers is said at once, with what it said", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-dbpy-"));
    try {
      const broken = path.join(dir, "python");
      fs.writeFileSync(broken, "#!/bin/sh\necho 'Unknown option: -P' >&2\nexit 2\n", { mode: 0o755 });
      const got = started(broken);
      assert.notEqual(got.status, 0);
      assert.match(got.said, /the database service did not start .*ended \(exit 2\); it said:\nUnknown option: -P/);
      assert.ok(got.ms < 10_000, `said after ${got.ms} ms`);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

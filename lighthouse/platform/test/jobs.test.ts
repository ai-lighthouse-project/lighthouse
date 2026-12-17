// connections/services/jobs.ts: a program run as a job of a real supervisor (test/supervisor.ts) -- run to its end, its
// exit status, stdout and stderr apart, in the folder and environment given; killed past its time; one not on the PATH
// refused as Node's spawn refuses it (ENOENT), none started; its stdout streamed as it prints, bytes whole, however
// many; forgotten by the supervisor once it has ended; and a platform under no supervisor runs none, saying so.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { jobsOf, NO_JOBS } from "../src/connections/services/jobs.ts";
import { NO_SUPERVISOR } from "../src/interfaces/services.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

let sup: TestSupervisor;
before(async () => {
  sup = await startSupervisor("gx-jobs-");
});
after(() => sup.stop());

describe("a job of the supervisor", () => {
  it("runs to its end: its exit status, stdout and stderr apart, in its folder and environment", async () => {
    const folder = fs.realpathSync(fs.mkdtempSync(path.join(sup.home, "work-")));
    const got = await sup.jobs.run(["/bin/sh", "-c", 'echo "out $WORD $(pwd)"; echo "err" >&2; exit 3'], {
      wait: 20,
      env: { PATH: process.env.PATH, WORD: "hi" },
      cwd: folder,
    });
    assert.deepEqual(got, { code: 3, stdout: `out hi ${folder}\n`, stderr: "err\n", timedOut: false });
    const ok = await sup.jobs.run(["true"], { wait: 20 });
    assert.deepEqual(ok, { code: 0, stdout: "", stderr: "", timedOut: false });
    assert.deepEqual(
      (await sup.client.list()).filter((p) => p.name.startsWith("job-")),
      [],
      "forgotten once ended",
    );
  });

  it("reads nothing from its stdin", async () => {
    const got = await sup.jobs.run(["cat"], { wait: 20 });
    assert.deepEqual(got, { code: 0, stdout: "", stderr: "", timedOut: false });
  });

  it("is killed past its time", async () => {
    const began = Date.now();
    // (3 s: room for the shell's start and its echo on a loaded machine, which 0.5 s was not; its sleep, 30, still
    // ends only by the kill)
    const got = await sup.jobs.run(["/bin/sh", "-c", "echo before; sleep 30"], { wait: 3 });
    assert.equal(got.timedOut, true);
    assert.equal(got.code, null); // (a signal ended it)
    assert.equal(got.stdout, "before\n");
    assert.ok(Date.now() - began < 10_000);
  });

  it("is refused where its program is not there, as spawn refuses it, and none is started", async () => {
    await assert.rejects(sup.jobs.run(["no-such-program-anywhere"], { wait: 5 }), { code: "ENOENT" });
    await assert.rejects(sup.jobs.run(["/no/such/program"], { wait: 5 }), { code: "ENOENT" });
    await assert.rejects(sup.jobs.run(["git"], { wait: 5, env: { PATH: "/nowhere" } }), { code: "ENOENT" });
    assert.deepEqual(
      (await sup.client.list()).filter((p) => p.name.startsWith("job-")),
      [],
    );
  });

  it("streams its stdout as it prints, every byte, however many", async () => {
    const big = 3 * 1024 * 1024 + 7;
    const { stdout, done } = await sup.jobs.stream(["/bin/sh", "-c", `head -c ${big} /dev/zero | tr '\\0' 'x'`], {
      wait: 60,
    });
    let n = 0;
    let other = false;
    stdout.on("data", (b: Buffer) => {
      n += b.length;
      if (b.some((c) => c !== 0x78)) other = true;
    });
    const ended = await done;
    await new Promise((ok) => (stdout.readableEnded ? ok(null) : stdout.once("end", ok)));
    assert.deepEqual(ended, { code: 0, stderr: "", timedOut: false });
    assert.equal(n, big);
    assert.equal(other, false);
  });
});

describe("no supervisor", () => {
  it("runs no program, saying so", async () => {
    assert.equal(jobsOf(null), NO_JOBS);
    await assert.rejects(NO_JOBS.run(["true"], { wait: 5 }), { message: NO_SUPERVISOR });
    await assert.rejects(NO_JOBS.stream(["true"], { wait: 5 }), { message: NO_SUPERVISOR });
  });
});

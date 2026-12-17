// edits.check (files/), which executor.test.ts has no room for: the edit guard asked for an agent of the instance's
// group, as an executor's own edits ask it.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { answers } from "../src/files/calls.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";

describe("edits.check (files/)", () => {
  it("answers as the edit guard does, for an agent of the instance's group", async () => {
    const asked: string[] = [];
    const table = answers(
      {
        guard: async (group, channel, path) => {
          asked.push(`${group} ${channel} ${path}`);
          return path.endsWith(".tex") ? "LaTeX has it open" : null;
        },
        request: async () => ({ status: 200, body: Buffer.alloc(0) }),
        jobs: NO_JOBS,
        runs: { check: async () => undefined, forget: () => undefined },
      },
      null,
      () => 0,
    );
    const c = { instance: { id: "e1", app: "executor", gatherer: "g" } } as unknown as CallContext;
    const check = (args: Record<string, unknown>) => table["edits.check"](c, args);
    assert.equal(await check({ path: "/w/a.tex", caller: { channel: "c1", gatherer: "g" } }), "LaTeX has it open");
    assert.equal(await check({ path: "/w/a.py", caller: { channel: "c1" } }), null);
    assert.equal(await check({ path: "/w/a.tex", caller: { channel: null } }), null); // (no agent's)
    await assert.rejects(
      Promise.resolve(check({ path: "/w/a.tex", caller: { channel: "c1", gatherer: "h" } })),
      /not of/,
    );
    // (1.25) a caller handed back naming its agent `agent`, or both alike; two agents refused
    assert.equal(await check({ path: "/w/b.tex", caller: { agent: "c1", gatherer: "g" } }), "LaTeX has it open");
    assert.equal(await check({ path: "/w/c.tex", caller: { channel: "c1", agent: "c1" } }), "LaTeX has it open");
    await assert.rejects(
      Promise.resolve(check({ path: "/w/a.tex", caller: { channel: "c1", agent: "c2" } })),
      (err: Error & { status?: number }) => err.status === 400 && /two agents/.test(err.message),
    );
    assert.deepEqual(asked, ["g c1 /w/a.tex", "g c1 /w/a.py", "g c1 /w/b.tex", "g c1 /w/c.tex"]);
  });
});

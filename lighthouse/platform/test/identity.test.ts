// (exec identity) A command a lighthouse_exec program runs through its executor is given its agent's identity in its
// environment -- the run token the agent's own call carried, never one the program gave, never another agent's --
// on this machine's executor alone, and nothing else a program calls, nor anything an agent calls itself, is changed.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { identified } from "../src/agents/identity.ts";
import { AgentTools } from "../src/agents/tools.ts";
import type { Jobs } from "../src/interfaces/services.ts";
import { app, inst, parts, ROWS } from "./agent_tools_parts.ts";

const its = (name: string) => ({ name, description: `${name}.`, input_schema: { type: "object", properties: {} } });
const jobs = {} as Jobs;

describe("identity.ts: who a program's command runs as", () => {
  it("gives the executor's run on this machine the agent, its call's token and the platform, over the program's own", () => {
    const run = inst("x1", "executor");
    const [, , , args] = identified(
      [
        "executor",
        "run",
        run,
        { command: "lighthouse actors list", env: { A: "1", LIGHTHOUSE_RUN_TOKEN: "forged", LIGHTHOUSE_AGENT: "c2" } },
      ],
      ROWS[0],
      "http://127.0.0.1:9",
      "t1",
    );
    assert.deepEqual(args, {
      command: "lighthouse actors list",
      env: { A: "1", LIGHTHOUSE_RUN_TOKEN: "t1", LIGHTHOUSE_AGENT: "c1", LIGHTHOUSE_PLATFORM: "http://127.0.0.1:9" },
    });
    const none = identified(["executor", "run", run, { command: "x" }], ROWS[0], "http://127.0.0.1:9", null);
    assert.equal((none[3].env as Record<string, unknown>).LIGHTHOUSE_RUN_TOKEN, null); // (none: unset, never inherited)
    const read = identified(["executor", "read", run, { path: "a" }], ROWS[0], "o", "t1");
    assert.deepEqual(read[3], { path: "a" }); // (not a command)
    const there = identified(
      ["executor", "run", inst("x2", "executor", { machine: "box" }), { command: "x" }],
      ROWS[0],
      "o",
      "t1",
    );
    assert.deepEqual(there[3], { command: "x" }); // (another machine's: no token goes there)
  });

  it("is given by tools.ts to a program's run alone, not to the agent's own calls", async () => {
    const executor = app("executor", { executor: true, tools: [its("run"), its("read")] });
    const { p, calls } = parts({ rows: ROWS, apps: [executor] });
    const g = new AgentTools({ ...p, jobs });
    g.origin = "http://127.0.0.1:9";
    await g.call(ROWS, "c1", "executor_run", { command: "lighthouse actors list" }, undefined, {
      token: "t1",
      program: true,
    });
    assert.deepEqual(calls.at(-1)?.[3], {
      command: "lighthouse actors list",
      env: { LIGHTHOUSE_AGENT: "c1", LIGHTHOUSE_RUN_TOKEN: "t1", LIGHTHOUSE_PLATFORM: "http://127.0.0.1:9" },
    });
    await g.call(ROWS, "c1", "executor_run", { command: "ls" }, undefined, { token: "t1" }); // (its translation's)
    assert.deepEqual(calls.at(-1)?.[3], { command: "ls" });
    await g.call(ROWS, "c1", "executor_read", { path: "a" }, undefined, { token: "t1", program: true });
    assert.deepEqual(calls.at(-1)?.[3], { path: "a" });
  });
});

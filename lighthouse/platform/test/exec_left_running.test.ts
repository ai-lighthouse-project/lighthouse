// lighthouse_exec (agents/exec.ts), the part exec_routing.test.ts has no room for: a command a program leaves running is its agent's background task. Its programs run as jobs of a real supervisor, each test skipped, saying why, where this machine can make no sandbox.
import assert from "node:assert/strict";
import { after, describe, it } from "node:test";
import {
  commandTask,
  DESCRIBED,
  EXEC_CALL,
  leftRunning,
  programRecords,
  Programs,
  TASK_STARTED,
  WAITED_ON,
  type Caller,
  type ProgramTool,
} from "../src/agents/exec.ts";
import { Sandboxes } from "../src/agents/sandbox.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-left-running-");

after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `not run: no sandbox here: ${made.why}` : false; // (selection/runners.py's NOT_RUN)

describe("exec.ts: a command a program leaves running, its agent's background task", () => {
  const run: ProgramTool = {
    name: "executor_run",
    description: "run.",
    inputSchema: {
      type: "object",
      required: ["command"],
      properties: {
        command: { type: "string" },
        background: { type: "boolean" },
        timeout: { type: "number" },
        [DESCRIBED]: { type: "string" },
        [WAITED_ON]: { type: "boolean" },
      },
    },
    kind: "machine",
    tool: "run",
    described: true,
  };
  const note: ProgramTool = {
    name: "notes_add",
    description: "add.",
    inputSchema: { type: "object", properties: { text: { type: "string" } } },
    kind: "app",
    app: "notes",
    tool: "add",
  };

  it("says which answer left one running, and what its task says", () => {
    assert.equal(leftRunning('{"id": "executor-1", "output": "", "next": 0, "running": true}'), "executor-1");
    for (const ended of ['{"id": "executor-1", "output": "ok", "code": 0}', '{"running": true}', "running", ""])
      assert.equal(leftRunning(ended), null, ended);
    assert.deepEqual(
      commandTask("e1", { command: "npm test", [DESCRIBED]: "Run the tests", [WAITED_ON]: true }, "r:1"),
      {
        task: "e1",
        kind: "command",
        how: "started",
        label: "Run the tests",
        call: "r:1",
        waited_on: true,
      },
    );
    const plain = commandTask("e2", { command: "make \n  all", [DESCRIBED]: "  ", [WAITED_ON]: "no" }, "r:2");
    assert.equal(plain.label, "make all"); // (a blank description: its command, on one line)
    assert.ok(!(WAITED_ON in plain)); // (not a boolean: not said)
    assert.equal((commandTask("e3", { command: "x".repeat(500) }, "r:3").label as string).length, 160);
  });

  it("is declared as the harnesses' record of one is: in its channel, which neither requires nor identifies it", () => {
    const writes: [string, Record<string, unknown>, Record<string, unknown>[], unknown[]][] = [];
    const { record } = programRecords({ write: (...w) => void writes.push(w), flush: async () => {} }, () => 7);
    record("g", "c1", TASK_STARTED, { task: "e1" });
    assert.deepEqual(writes, [
      [
        "g",
        { channel: "c1" },
        [{ type: TASK_STARTED, payload: { task: "e1", at: 7 } }],
        [{ name: TASK_STARTED, properties: [{ name: "channel", required: false, identifies: false }] }],
      ],
    ]);
  });

  it(
    "is recorded for each run left running -- in the background or past its wait -- with its call's id, never for one that ended",
    { skip },
    async () => {
      const sent: Record<string, unknown>[] = [];
      let made = 0;
      const call: Caller = async (name, args) => {
        made += 1;
        if (name === "notes_add")
          return { content: [{ type: "text", text: '{"running": true, "id": "n1"}' }], isError: false };
        sent.push(args);
        const id = `executor-${made}`;
        if (args.command === "false")
          return { content: [{ type: "text", text: `{"id": "${id}", "running": true}` }], isError: true };
        const runsOn = args.background === true || args.command === "sleep 200";
        const said = runsOn ? { id, output: "", next: 0, running: true } : { id, output: "ok\n", code: 0 };
        return { content: [{ type: "text", text: JSON.stringify(said) }], isError: false };
      };
      const recs: [string, Record<string, unknown>][] = [];
      const recorder = {
        record: (k: string, p: Record<string, unknown>) => void recs.push([k, p]),
        flush: async () => {},
      };
      const code = [
        "m = lighthouse.machine",
        "m.run('npm test', background=True, waited_on=True, description='Run the tests')",
        "m.run('npm run serve', background=True, waited_on=False)",
        "m.run('make\\n  all', background=True)",
        "m.run('true')",
        "m.run('sleep 200', timeout=1)",
        "lighthouse.app('notes').add('x')",
        "try:\n    m.run('false', background=True)\nexcept lighthouse.ToolError:\n    pass",
      ].join("\n");
      const got = await new Programs({ jobs }).run("c1", { code }, [run, note], call, undefined, recorder);
      assert.equal(got.isError, false, JSON.stringify(got));
      for (const a of sent) assert.ok(!(WAITED_ON in a) && !(DESCRIBED in a), JSON.stringify(a)); // (never the executor's)
      const runId = recs.find(([k]) => k === EXEC_CALL)?.[1].run as string;
      const tasks = recs.filter(([k]) => k === TASK_STARTED).map(([, p]) => p);
      assert.deepEqual(tasks, [
        {
          task: "executor-1",
          kind: "command",
          how: "started",
          label: "Run the tests",
          call: `${runId}:1`,
          waited_on: true,
        },
        {
          task: "executor-2",
          kind: "command",
          how: "started",
          label: "npm run serve",
          call: `${runId}:2`,
          waited_on: false,
        },
        { task: "executor-3", kind: "command", how: "started", label: "make all", call: `${runId}:3` },
        { task: "executor-5", kind: "command", how: "started", label: "sleep 200", call: `${runId}:5` },
      ]);
      // each after its own call's record; the exec_call keeps what the program gave
      const order = recs.map(([k, p]) => (k === EXEC_CALL ? `call ${p.n}` : k === TASK_STARTED ? `task ${p.call}` : k));
      assert.equal(order.indexOf(`task ${runId}:2`), order.indexOf("call 2") + 1);
      const second = recs.find(([k, p]) => k === EXEC_CALL && p.n === 2)?.[1].input as Record<string, unknown>;
      assert.equal(second[WAITED_ON], false);
    },
  );
});

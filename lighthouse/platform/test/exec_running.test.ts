// What runs, the agent's own (DESIGN.md, "Step 33": "What runs, the agent's own", 2026-12-08): an agent's programs
// listed and stopped (agents/exec.ts's `running`, `kill`), its commands in flight stopped with a program however it ends
// (running.ts's `endCommands`), lighthouse_running and lighthouse_kill through tools.ts's `call` -- the calling agent's own
// alone, a program its harness stopped waiting for among them -- and no program past its time where no platform stops
// it (exec/watch.py's `wall`). Programs run as exec.test.ts's do, as jobs of a real supervisor, each such test skipped,
// saying why, where this machine can make no sandbox.
import assert from "node:assert/strict";
import path from "node:path";
import { after, describe, it } from "node:test";
import {
  EXEC,
  EXEC_ENDED,
  execFolder,
  KILL,
  Programs,
  RUNNING,
  TIME,
  type Caller,
  type ProgramTool,
} from "../src/agents/exec.ts";
import { FLAGS, Sandboxes, type Made } from "../src/agents/sandbox.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { AG_TOOL_NAMES } from "../src/agents/told.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { app, parts, ROWS, text } from "./agent_tools_parts.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-running-");
after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `not run: no sandbox here: ${made.why}` : false; // (selection/runners.py's NOT_RUN)

const tool = (name: string, kind: ProgramTool["kind"], more: Partial<ProgramTool> = {}): ProgramTool => ({
  name,
  description: `${name}'s description.`,
  inputSchema: { type: "object", properties: {} },
  kind,
  ...more,
});
const said = (t: string, isError = false): ToolResult => ({ content: [{ type: "text", text: t }], isError });
/** The tools a program here is given but its executor's, and a caller answering each at once. */
const TOOLS: ProgramTool[] = [tool("actors_list", "agent")];
const answers: Caller = async () => said("[]");

/** An executor's commands as a fake answers them (its run, running and stop: apps/executor's): a command waited for
 * runs until it is stopped; one in the background answers at once. */
function executor() {
  const commands = new Map<string, { call: string; command: string; end: (code: number) => void }>();
  const stopped: string[] = [];
  let k = 0;
  const call: Caller = (name, args) => {
    if (name === "executor_run") {
      const id = `executor-${++k}`;
      const kept = { call: String(args.call), command: String(args.command) };
      if (args.background === true) {
        commands.set(id, { ...kept, end: () => {} });
        return Promise.resolve(said(JSON.stringify({ id, output: "", next: 0, running: true })));
      }
      return new Promise((resolve) =>
        commands.set(id, { ...kept, end: (code) => resolve(said(JSON.stringify({ id, output: "", code }))) }),
      );
    }
    if (name === "executor_running") {
      const listed = [...commands].map(([id, c]) => ({ id, call: c.call, command: c.command }));
      return Promise.resolve(said(JSON.stringify({ commands: listed })));
    }
    if (name === "executor_stop") {
      const id = String(args.id);
      stopped.push(id);
      commands.get(id)?.end(-15);
      commands.delete(id);
      return Promise.resolve(said(JSON.stringify({ id, code: -15 })));
    }
    return Promise.resolve(said("Shown."));
  };
  return { call, stopped, commands };
}
const MACHINE: ProgramTool[] = [
  tool("executor_run", "machine", {
    tool: "run",
    described: true,
    inputSchema: {
      type: "object",
      required: ["command"],
      properties: {
        command: { type: "string" },
        background: { type: "boolean" },
        description: { type: "string" },
        waited_on: { type: "boolean" },
      },
    },
  }),
  tool("executor_running", "machine", { tool: "running" }),
  tool("executor_stop", "machine", {
    tool: "stop",
    inputSchema: { type: "object", required: ["id"], properties: { id: { type: "string" } } },
  }),
];
/** `ok()` come true, waited for (60 s at most: a program's start -- its sandbox, Python, the library -- takes 1.5 s with
 * many at once on a loaded machine, so a cap of a few seconds was missed; it returns as soon as it is). */
const until = async (ok: () => boolean, what: string) => {
  const end = Date.now() + 60_000;
  while (!ok() && Date.now() < end) await new Promise((r) => setTimeout(r, 50));
  assert.ok(ok(), what);
};

describe("exec.ts: what runs, the agent's own (lighthouse_running, lighthouse_kill)", () => {
  it("stops a program killed while its job is still starting, once it has started", { skip }, async () => {
    // (a program is listed before its job starts: lighthouse_kill in that window -- its job's start slowed here, as a
    // loaded machine slows it -- was lost, the program run on and the kill answered `stopping` after its wait)
    const slow = {
      ...jobs,
      run: jobs.run.bind(jobs),
      stream: jobs.stream.bind(jobs),
      talk: async (argv: readonly string[], o: Parameters<typeof jobs.talk>[1]) => {
        await new Promise((r) => setTimeout(r, 1000));
        return jobs.talk(argv, o);
      },
    };
    const programs = new Programs({ jobs: slow, sandboxes: new Sandboxes({ jobs }) });
    const going = programs.run(
      "c1",
      { code: "import time\nprint('started', flush=True)\ntime.sleep(60)\nprint('never')", timeout: 120 },
      TOOLS,
      answers,
    );
    await until(() => programs.running("c1").length === 1, "it listed");
    const [listed] = programs.running("c1");
    assert.equal(await programs.kill("c1", listed.id), true); // (its job not started yet as it is killed)
    const said = text(await going);
    assert.ok(said.endsWith(`(stopped: ${KILL})`) && !said.includes("never"), said);
    assert.deepEqual(programs.running("c1"), []);
  });

  it(
    "lists an agent's own programs and stops one as Esc does, its record saying so; another's id is none",
    { skip },
    async () => {
      const programs = new Programs({ jobs });
      const recs: [string, Record<string, unknown>][] = [];
      const recorder = {
        record: (k: string, p: Record<string, unknown>) => void recs.push([k, p]),
        flush: async () => {},
      };
      // (what it prints before its call reaches the platform before the call, so is in the answer once the call is
      // counted: printed after it, a kill could come before the print did -- 2026-12-09)
      const long = programs.run(
        "c1",
        {
          code: "import lighthouse, time\nprint('started', flush=True)\nlighthouse.actors.list()\ntime.sleep(60)\nprint('never')",
          description: "Wait  a\nminute",
          timeout: 120,
        },
        TOOLS,
        answers,
        undefined,
        recorder,
      );
      await until(() => programs.running("c1")[0]?.calls === 1, "its call listed");
      const [listed] = programs.running("c1");
      assert.deepEqual(
        { ...listed, id: "", seconds: 0 },
        {
          id: "",
          description: "Wait a minute",
          seconds: 0,
          timeout: 120,
          calls: 1,
          last: "actors_list",
          waiting: false,
        },
      );
      assert.ok(listed.seconds > 0 && listed.seconds < 60);
      assert.deepEqual(programs.running("c2"), []); // another agent's: none of its
      assert.equal(await programs.kill("c2", listed.id), null); // ... nor its to stop: the same as no program
      assert.equal(programs.running("c1").length, 1);
      const started = Date.now();
      assert.equal(await programs.kill("c1", listed.id), true);
      assert.ok(Date.now() - started < 5000);
      const got = await long;
      assert.equal(text(got), `started\n\n(stopped: ${KILL})`);
      assert.equal(got.isError, true);
      const ended = recs.find(([k]) => k === EXEC_ENDED)?.[1] ?? {};
      assert.deepEqual([ended.ok, ended.stopped, ended.run], [false, "killed", listed.id]);
      assert.deepEqual(programs.running("c1"), []); // its place free: nothing left of it
      assert.equal(await programs.kill("c1", listed.id), null);
      // Esc's record says it too (Esc pressed as the program's call comes: it runs, not at a fixed time)
      const esc = new AbortController();
      const pressing: Caller = (name, args, signal) => {
        setImmediate(() => esc.abort());
        return answers(name, args, signal);
      };
      recs.length = 0;
      const code = "import lighthouse, time\nlighthouse.actors.list()\ntime.sleep(60)";
      await programs.run("c1", { code }, TOOLS, pressing, esc.signal, recorder);
      assert.equal(recs.find(([k]) => k === EXEC_ENDED)?.[1].stopped, "cancelled");
    },
  );

  it(
    "stops a command it is waiting on with it -- killed or past its time -- and leaves one in the background running",
    { skip },
    async () => {
      const programs = new Programs({ jobs });
      const machine = executor();
      const code = [
        "import lighthouse",
        "lighthouse.machine.run('serve', background=True, waited_on=False)",
        "print('waiting', flush=True)",
        "lighthouse.machine.run('sleep 100', description='Wait a long time')",
        "print('never')",
      ].join("\n");
      const long = programs.run("c1", { code, timeout: 120 }, MACHINE, machine.call);
      await until(
        () => programs.running("c1")[0]?.waiting === true && machine.commands.size === 2,
        "its command running",
      );
      assert.equal(programs.running("c1")[0].last, "executor_run: Wait a long time");
      const [id] = programs.running("c1").map((p) => p.id);
      assert.equal(await programs.kill("c1", id), true);
      assert.equal(text(await long), `waiting\n\n(stopped: ${KILL})\n(its command stopped with it: Wait a long time)`);
      assert.deepEqual(machine.stopped, ["executor-2"]); // the one it waited on; the server left running, its task
      assert.deepEqual([...machine.commands.keys()], ["executor-1"]);
      // past its time: the same
      const late = await programs.run(
        "c1",
        // (its time counted from its job's start: the sandbox, Python and the library first -- 0.4 s alone, 1.5 s
        // with 24 at once on a loaded machine (2026-12-09) -- so 1 s was often over before its call was made)
        { code: "lighthouse.machine.run('sleep 100')", timeout: 5 },
        MACHINE,
        machine.call,
      );
      assert.equal(text(late), "(no output)\n(stopped: it ran past its 5 s)\n(its command stopped with it: sleep 100)");
      assert.deepEqual(machine.stopped, ["executor-2", "executor-3"]);
    },
  );

  it("says why a command it was waiting on was not stopped: an executor that lists none", { skip }, async () => {
    const machine = executor();
    const esc = new AbortController();
    const programs = new Programs({ jobs });
    const going = programs.run(
      "c1",
      { code: "lighthouse.machine.run('sleep 100')" },
      MACHINE.slice(0, 1),
      machine.call,
      esc.signal,
    );
    await until(() => machine.commands.size === 1, "its command running");
    esc.abort();
    assert.equal(
      text(await going),
      "(no output)\n(stopped: its call was cancelled)\n(its command not stopped: sleep 100 -- its executor lists none)",
    );
    machine.commands.get("executor-1")?.end(0);
  });
});

describe("watch.py: no program past its time", () => {
  it(
    "is stopped by its watcher past its time where no platform stops it: a platform gone meanwhile",
    { skip },
    async () => {
      // the watcher alone, as the supervisor runs it, its platform gone: nothing but itself stops its child
      const python = (made as Made).python.executable;
      const watch = path.join(execFolder(), "watch.py");
      const started = Date.now();
      const end = await jobs.run(
        [python, ...FLAGS, watch, JSON.stringify({ wall: 1 }), "--", python, "-c", "import time; time.sleep(60)"],
        { wait: 30 },
      );
      assert.ok(Date.now() - started < 10_000, `${Date.now() - started} ms`);
      assert.deepEqual([end.timedOut, end.code], [false, 137]);
      assert.ok(end.stderr.split("\n").includes(TIME), end.stderr);
      // ... and a program the watcher stopped first is answered as past its time, its record saying so
      const recs: [string, Record<string, unknown>][] = [];
      const recorder = {
        record: (k: string, p: Record<string, unknown>) => void recs.push([k, p]),
        flush: async () => {},
      };
      const got = await new Programs({ jobs, limits: { beyond: -0.5 } }).run(
        "c1",
        { code: "print('started', flush=True)\nimport time\ntime.sleep(60)", timeout: 5 }, // (its start first)
        TOOLS,
        answers,
        undefined,
        recorder,
      );
      assert.equal(text(got), "started\n\n(stopped: it ran past its 5 s)");
      assert.equal(recs.find(([k]) => k === EXEC_ENDED)?.[1].stopped, "time");
    },
  );
});

describe("tools.ts: lighthouse_running and lighthouse_kill, the calling agent's own", () => {
  it(
    "lists and stops the caller's own program and commands alone, the caller the call's: a program its harness stopped waiting for among them",
    { skip },
    async () => {
      const its = (name: string) => ({
        name,
        description: `${name}.`,
        input_schema: { type: "object", properties: {} },
      });
      const executor = app("executor", {
        executor: true,
        tools: [its("run"), its("running"), its("stop"), its("stop_agent")],
      });
      const { p } = parts({ rows: ROWS, apps: [app("book"), executor] });
      // the executor's commands, each its agent's (its caller's channel), as apps/executor's `running` lists them
      const commands = [
        { id: "executor-1", call: "toolu_1", channel: "c1", command: "pytest -q" },
        { id: "executor-2", call: "toolu_2", channel: "c2", command: "npm run dev" },
      ];
      const asked: [string, string | null, Record<string, unknown>][] = [];
      p.call = async (_a, _i, tool, args, caller) => {
        asked.push([tool, caller.channel, args]);
        const own = commands.filter((c) => c.channel === caller.channel);
        if (tool === "running")
          return { content: [{ type: "text", text: JSON.stringify({ commands: own }) }], isError: false };
        if (tool === "stop") {
          commands.splice(
            commands.findIndex((c) => c.id === args.id),
            1,
          );
          return { content: [{ type: "text", text: JSON.stringify({ id: args.id, code: -15 }) }], isError: false };
        }
        return { content: [{ type: "text", text: `${tool} done` }], isError: false };
      };
      const g = new AgentTools({ ...p, jobs });
      const names = (await g.tools("g")).map((t) => t.name);
      assert.ok(names.includes(RUNNING) && names.includes(KILL) && AG_TOOL_NAMES.includes(KILL));
      const json = async (actor: string, name: string, args: Record<string, unknown> = {}) => {
        const got = await g.call(ROWS, actor, name, args);
        assert.equal(got.isError, false, text(got));
        return JSON.parse(text(got)) as Record<string, unknown>;
      };
      // c1's program, its call still open: what a harness that moved it to the background (Claude Code, past 120 s)
      // leaves -- the platform's side of it the same as waiting
      const code = "import time\nprint('started', flush=True)\ntime.sleep(60)\nprint('never')";
      const going = g.call(ROWS, "c1", EXEC, { code, description: "Wait on the run", timeout: 300 });
      let listed: Record<string, unknown> = {};
      for (const end = Date.now() + 60_000; Date.now() < end;) {
        // (60 s at most, as soon as it is: a program's start, 1.5 s with many at once on a loaded machine)
        listed = await json("c1", RUNNING);
        if ((listed.programs as unknown[]).length) break;
        await new Promise((r) => setTimeout(r, 50));
      }
      assert.equal((listed.programs as unknown[]).length, 1, `listed: ${JSON.stringify(listed)}`);
      const [program] = listed.programs as Record<string, unknown>[];
      assert.deepEqual([program.description, program.timeout], ["Wait on the run", 300]);
      assert.deepEqual(
        (listed.commands as Record<string, unknown>[]).map((c) => c.id),
        ["executor-1"],
      );
      assert.equal(asked.find(([tool]) => tool === "running")?.[1], "c1"); // its executor asked as c1
      // c2 sees none of c1's, and may stop none of them: refused as an id of none
      const theirs = await json("c2", RUNNING);
      assert.deepEqual([theirs.programs, (theirs.commands as { id: string }[]).map((c) => c.id)], [[], ["executor-2"]]);
      for (const id of [program.id, "executor-1"]) {
        const refused = await g.call(ROWS, "c2", KILL, { id });
        assert.equal(refused.isError, true);
        assert.equal(
          text(refused),
          `${KILL}: ${id}: no program or command of yours runs with that id -- ${RUNNING} lists them`,
        );
      }
      assert.ok(!asked.some(([tool]) => tool === "stop"));
      // c1 stops its program: answered once it ended; its call answered so; its place free
      assert.deepEqual(await json("c1", KILL, { id: program.id }), { id: program.id, stopped: "program" });
      const answered = text(await going); // (what it printed, if it began yet: exec.test.ts's)
      assert.ok(answered.endsWith(`\n(stopped: ${KILL})`) && !answered.includes("never"), answered);
      assert.deepEqual((await json("c1", RUNNING)).programs, []);
      assert.equal(text(await g.call(ROWS, "c1", EXEC, { code: "print('again')" })), "again\n");
      // ... and its command, by the executor's stop, as c1
      assert.deepEqual(await json("c1", KILL, { id: "executor-1" }), {
        id: "executor-1",
        stopped: "command",
        code: -15,
      });
      assert.deepEqual(
        asked.filter(([tool]) => tool === "stop").map(([, ch, a]) => [ch, a.id]),
        [["c1", "executor-1"]],
      );
      assert.deepEqual(
        commands.map((c) => c.id),
        ["executor-2"],
      );
      const none = await g.call(ROWS, "c1", KILL, {});
      assert.equal(text(none), `${KILL}: \`id\`, a program's or a command's, as ${RUNNING} lists it`);
    },
  );
});

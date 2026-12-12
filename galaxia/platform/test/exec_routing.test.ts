// galaxia_exec as part of routing (DESIGN.md, "Step 33"; agents/tools.ts): the tool listed and told, a program given
// its agent's tools -- its executor's by the executor rule, the Local one where none is held -- each of its calls routed
// and refused as the agent's own, and what it did recorded in its agent's channel, its end before its answer. Its
// programs run as exec.test.ts's do, as jobs of a real supervisor, each such test skipped, saying why, where this
// machine can make no sandbox.
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { after, describe, it } from "node:test";
import {
  commandTask,
  DESCRIBED,
  EXEC,
  EXEC_CALL,
  EXEC_ENDED,
  EXEC_STARTED,
  leftRunning,
  programRecords,
  Programs,
  TASK_STARTED,
  WAITED_ON,
  type Caller,
  type ProgramTool,
} from "../src/agents/exec.ts";
import { Sandboxes } from "../src/agents/sandbox.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { coordinatesGroup, type Row } from "../src/interfaces/agents.ts";
import { LEAD_WHY } from "../src/relationships/access/access.ts";
import { AG_TOOL_NAMES, AG_TOOLS, CLI, PROGRAMS, PYTHON } from "../src/agents/told.ts";
import type { Jobs } from "../src/interfaces/services.ts";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import { app, CHAT_APP, inst, OPEN_RUNS, parts, req, ROWS, text } from "./agent_tools_parts.ts";

/** Chat's tool with no response (1.13), as programs call it: galaxia.say */
const SAY = "chat_say";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-routing-");
after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `not run: no sandbox here: ${made.why}` : false; // (selection/runners.py's NOT_RUN)

describe("tools.ts: galaxia_exec, part of routing", () => {
  it("gives a program its executor's tools where no executor window is held yet: the Local one, as a translation's", async () => {
    const its = (name: string) => ({ name, description: `${name}.`, input_schema: { type: "object", properties: {} } });
    // (replace, which edit with one pair does, and port, not built: the executor's still, never a program's)
    const executor = app("executor", {
      executor: true,
      tools: [its("run"), its("read"), its("replace"), its("port"), its("stop_agent")],
    });
    const { p } = parts({ rows: ROWS, apps: [app("book"), executor] });
    const g = new AgentTools({ ...p, jobs });
    assert.equal(await p.executorApp(p.executors(), ROWS[0]), null); // (none held: its launch's own lookup)
    const machine = (await g.programTools(ROWS[0])).filter((t) => t.kind === "machine");
    assert.deepEqual(
      machine.map((t) => [t.name, t.tool]),
      [
        ["executor_run", "run"],
        ["executor_read", "read"],
      ],
    );
    // no folder, no Local executor to open for it (serving.ts's `machine` refuses the same): none
    const nowhere = { ...ROWS[0], cwd: "" };
    assert.deepEqual(
      (await g.programTools(nowhere)).filter((t) => t.kind === "machine"),
      [],
    );
    const none = parts({ rows: ROWS, apps: [app("book")] });
    const without = new AgentTools({ ...none.p, jobs });
    assert.deepEqual(
      (await without.programTools(ROWS[0])).filter((t) => t.kind === "machine"),
      [],
    );
  });
  it(
    "is listed, told and given its tools; each of its calls is routed and refused as the agent's own",
    { skip },
    async () => {
      const { p, calls } = parts({ rows: ROWS, usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] } });
      const g = new AgentTools({ ...p, jobs });
      assert.ok(AG_TOOL_NAMES.includes(EXEC) && (await g.tools("g")).some((t) => t.name === EXEC));
      assert.ok(g.instructions().includes(PROGRAMS) && !g.instructions().includes(PYTHON));
      assert.ok(g.instructions(true).includes(CLI + " " + PYTHON) && !g.instructions(true).includes(PROGRAMS));
      const listed = await g.programTools(ROWS[0]);
      assert.ok(!listed.some((t) => t.name === EXEC));
      assert.deepEqual(
        listed.filter((t) => t.kind === "app").map((t) => [t.name, t.app, t.tool]),
        [
          ["book_add", "book", "add"],
          ["notes_add", "notes", "add"],
        ],
      );
      const program = (args: string) =>
        `import galaxia\ntry:\n    print(galaxia.call('book_add'${args}))\nexcept galaxia.ToolError as e:\n    print(e)`;
      // c1 may use b1: the call routed to it, as c1's
      assert.equal(text(await g.call(ROWS, "c1", EXEC, { code: program("") })), "book_add on b1\n");
      assert.equal(calls.at(-1)?.[4].channel, "c1");
      // c2 may not use b2: refused in the very words its own call is
      const direct = await g.call(ROWS, "c2", "book_add", { instance: "b2" });
      assert.equal(direct.isError, true);
      const asked = program(", {'instance': 'b2'}");
      assert.equal(text(await g.call(ROWS, "c2", EXEC, { code: asked })), text(direct) + "\n");
    },
  );

  it("records MCP provenance in the agent's channel without changing tool output", { skip }, async () => {
    const rows = [
      { ...ROWS[0], harness: "claude" },
      { ...ROWS[1], harness: "codex" },
    ];
    const { p } = parts({ rows });
    const recs: { channel: string; kind: string; payload: Record<string, unknown> }[] = [];
    const tools = new AgentTools({
      ...p,
      jobs,
      record: (_group, channel, kind, payload) => void recs.push({ channel, kind, payload }),
      flushRecords: async () => {},
    });
    const gateway = new AgentRoutes({ tools, sessions: p.sessions, now: Date.now, runs: OPEN_RUNS });
    const output = "[galaxia-exec-run=00000000-0000-4000-8000-000000000000]";
    const run = async (actor: string, id: number, metadata?: Record<string, unknown>) => {
      const got = await gateway.mcp(
        req(
          "/mcp/" + actor,
          {
            jsonrpc: "2.0",
            id,
            method: "tools/call",
            params: { name: EXEC, arguments: { code: "print(" + JSON.stringify(output) + ")" }, _meta: metadata },
          },
          actor,
        ),
      );
      assert.equal(got.status, 200);
      assert.equal(text(JSON.parse(got.body.toString()).result), output + "\n");
    };

    await run("c1", 1, { "claudecode/toolUseId": "toolu_test", channel: "other", callId: "other-harness" });
    await run("c1", 2);
    await run("c1", 3, { "claudecode/toolUseId": { id: "invalid" }, callId: "other-harness" });

    const codex = { itemId: "fc_wrapper", threadId: "thread_test", sessionId: "unused", channel: "other" };
    await Promise.all([
      run("c2", 1, { ...codex, callId: "exec-a" }),
      run("c2", 2, { ...codex, callId: "exec-b" }),
      run("c2", 3, { ...codex, callId: "exec-a" }),
    ]);

    assert.deepEqual(
      recs.filter((r) => r.channel === "c1").map((r) => [r.kind, r.payload.native_call]),
      [
        [EXEC_ENDED, { harness: "claude", call_id: "toolu_test" }],
        [EXEC_ENDED, undefined],
        [EXEC_ENDED, undefined],
      ],
    );
    const starts = recs.filter((r) => r.channel === "c2" && r.kind === EXEC_STARTED);
    const ends = recs.filter((r) => r.channel === "c2" && r.kind === EXEC_ENDED);
    assert.equal(new Set(starts.map((r) => r.payload.run)).size, 3);
    const native = (call_id: string) => ({
      harness: "codex",
      call_id,
      item_id: "fc_wrapper",
      thread_id: "thread_test",
    });
    assert.deepEqual(
      starts.map((r) => r.payload.native_call).sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b))),
      [native("exec-a"), native("exec-a"), native("exec-b")],
    );
    assert.deepEqual(
      new Map(ends.map((r) => [r.payload.run, r.payload.native_call])),
      new Map(starts.map((r) => [r.payload.run, r.payload.native_call])),
    );
    assert.ok(recs.every((r) => r.channel === "c1" || r.channel === "c2"));
  });

  it(
    "records each call a program makes and its end, in its agent's channel, the end written before it answers",
    { skip },
    async () => {
      const { p } = parts({
        rows: ROWS,
        apps: [app("book"), app("notes", { access: "group" }), CHAT_APP],
        usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] },
      });
      const recs: { group: string; channel: string; kind: string; payload: Record<string, unknown> }[] = [];
      let flushed = 0;
      const g = new AgentTools({
        ...p,
        jobs,
        record: (group, channel, kind, payload) => recs.push({ group, channel, kind, payload }),
        // a slow writer: the answer must wait for it
        flushRecords: () => new Promise<void>((r) => setTimeout(() => r(void (flushed = Date.now())), 300)),
      });
      assert.ok((await g.programTools(ROWS[0])).some((t) => t.name === SAY));
      const code = [
        "import galaxia",
        "galaxia.say('checking the book', 'progress_update')",
        "print(galaxia.call('book_add', {'title': 'x'}))",
        "try:",
        "    galaxia.call('galaxia_exec', {'code': '1'})",
        "except galaxia.ToolError as e:",
        "    print(e)",
      ].join("\n");
      const got = await g.call(ROWS, "c1", EXEC, { code });
      const answered = Date.now();
      assert.equal(text(got), "book_add on b1\ngalaxia_exec: a program can't run another program\n");
      assert.ok(flushed > 0 && answered >= flushed, "answered before its records were written");
      assert.deepEqual(
        recs.map((r) => [r.group, r.channel, r.kind]),
        [
          ["g", "c1", EXEC_CALL],
          ["g", "c1", EXEC_CALL],
          ["g", "c1", EXEC_CALL],
          ["g", "c1", EXEC_ENDED],
        ],
      );
      const run = recs[0].payload.run;
      assert.ok(typeof run === "string" && recs.every((r) => r.payload.run === run));
      const calls = recs.slice(0, 3).map((r) => r.payload);
      assert.deepEqual(
        calls.map((c) => [c.n, c.tool, c.kind, c.ok, c.output]),
        [
          [1, SAY, "app", true, "Shown."],
          [2, "book_add", "app", true, "book_add on b1"],
          [3, EXEC, null, false, "galaxia_exec: a program can't run another program"],
        ],
      );
      assert.deepEqual(calls[0].input, { text: "checking the book", type: "progress_update" });
      assert.equal(calls[1].short, "add");
      const ended = recs[3].payload;
      assert.equal(ended.code_sha256, crypto.createHash("sha256").update(code, "utf8").digest("hex"));
      assert.deepEqual([ended.ok, ended.exit, ended.calls], [true, 0, 3]);
      // another agent's program: its records in its own channel
      recs.length = 0;
      await g.call(ROWS, "c2", EXEC, { code: "import galaxia\ngalaxia.say('hi')" });
      assert.deepEqual([...new Set(recs.map((r) => r.channel))], ["c2"]);
    },
  );

  it(
    "reads its agent's row again at each call: a lead made ordinary while it runs is never taken for its group's coordinator agent",
    { skip },
    async () => {
      // A lead's row says "coordinator" (step 26: relationships/' `marked` adds its `lead`, read from the leads'
      // records then). Its subagent closed while its program runs: leads.ts's `release` sets its role back, then drops
      // its record. A row read as the program started, its role still "coordinator", its record gone, was its group's
      // coordinator agent's: every instance of the group (the 86 Browsers of 2026-12-07).
      const [b1, b2] = [inst("b1", "book"), inst("b2", "book")];
      const rows: Row[] = [{ session_id: "p1", gatherer: "g", cwd: "/w", harness: "claude", role: "coordinator" }];
      const leads = ["p1"];
      const { p, calls } = parts({
        rows,
        leads,
        usable: (row) =>
          coordinatesGroup(row)
            ? [
                [b1, LEAD_WHY],
                [b2, LEAD_WHY],
              ]
            : [[b1, "your task (task:1)"]],
      });
      p.sessions = async () => rows.map((r) => ({ ...r })); // (each read the agent service's anew, as its answers are)
      const call = p.call;
      p.call = async (...a: Parameters<typeof call>) => {
        const got = await call(...a);
        if (calls.length === 1) {
          rows[0].role = null; // its subagent closed after the program's first call: its role, then its record
          leads.length = 0;
        }
        return got;
      };
      const g = new AgentTools({ ...p, jobs });
      const code = [
        "import galaxia",
        "for i in range(2):",
        "    try:",
        "        print(galaxia.call('book_add'))",
        "    except galaxia.ToolError as e:",
        "        print(e)",
      ].join("\n");
      assert.equal(text(await g.call(await p.sessions(), "p1", EXEC, { code })), "book_add on b1\nbook_add on b1\n");
      // a coordinator agent the user started still has every instance of its group, in a program as in a call
      rows.push({ session_id: "c", gatherer: "g", cwd: "/w", harness: "claude", role: "coordinator" });
      const asks = "import galaxia\nprint(galaxia.call('book_add', {'instance': 'b2'}))";
      assert.equal(text(await g.call(await p.sessions(), "c", EXEC, { code: asks })), "book_add on b2\n");
    },
  );
});

describe("exec.ts: a command's description, the user's, never the executor's", () => {
  const its = (name: string, properties: Record<string, object> = {}) => ({
    name,
    description: `${name}.`,
    input_schema: { type: "object", required: ["command"], properties: { command: { type: "string" }, ...properties } },
  });

  it("is given the executor's run alone, last among its arguments, the platform's", async () => {
    const executor = app("executor", { executor: true, tools: [its("run", { cwd: { type: "string" } }), its("read")] });
    const { p } = parts({ rows: ROWS, apps: [executor] });
    const g = new AgentTools({ ...p, jobs });
    const machine = (await g.programTools(ROWS[0])).filter((t) => t.kind === "machine");
    const run = machine.find((t) => t.tool === "run") as ProgramTool;
    assert.deepEqual(Object.keys(run.inputSchema.properties ?? {}), ["command", "cwd", DESCRIBED, WAITED_ON]);
    assert.equal(run.described, true);
    assert.deepEqual(run.inputSchema.required, ["command"]); // (not required: as Bash's)
    const read = machine.find((t) => t.tool === "read") as ProgramTool;
    assert.ok(!(DESCRIBED in (read.inputSchema.properties ?? {})) && !read.described);
    assert.ok(!(WAITED_ON in (read.inputSchema.properties ?? {})));
  });

  it(
    "never changes what runs: the executor's arguments the same with it, without it, empty or long; its record keeps it",
    { skip },
    async () => {
      const run: ProgramTool = {
        name: "executor_run",
        description: "run.",
        inputSchema: {
          type: "object",
          required: ["command"],
          properties: { command: { type: "string" }, cwd: { type: "string" }, [DESCRIBED]: { type: "string" } },
        },
        kind: "machine",
        tool: "run",
        described: true,
      };
      // an app's own argument of that name is its own: sent as given
      const note: ProgramTool = {
        name: "notes_add",
        description: "add.",
        inputSchema: { type: "object", properties: { description: { type: "string" } } },
        kind: "app",
        app: "notes",
        tool: "add",
      };
      const sent: [string, Record<string, unknown>][] = [];
      const call: Caller = async (name, args) => {
        sent.push([name, args]);
        return { content: [{ type: "text", text: JSON.stringify({ output: "ok\n", code: 0 }) }], isError: false };
      };
      const recs: Record<string, unknown>[] = [];
      const recorder = {
        record: (_k: string, payload: Record<string, unknown>) => void recs.push(payload),
        flush: async () => {},
      };
      const code = [
        "galaxia.machine.run('echo hi', cwd='/w')",
        "galaxia.machine.run('echo hi', cwd='/w', description='Say hello')",
        "galaxia.machine.run('echo hi', cwd='/w', description='')",
        "galaxia.machine.run('echo hi', cwd='/w', description='x' * 5000)",
        "galaxia.app('notes').add(description='its own')",
      ].join("\n");
      const got = await new Programs({ jobs }).run("c1", { code }, [run, note], call, undefined, recorder);
      assert.equal(got.isError, false, JSON.stringify(got));
      const runs = sent.filter(([name]) => name === "executor_run").map(([, args]) => args);
      assert.equal(runs.length, 4);
      const without = (a: Record<string, unknown>) => JSON.stringify({ ...a, call: null });
      for (const a of runs) {
        assert.ok(!(DESCRIBED in a), JSON.stringify(a));
        assert.equal(without(a), without(runs[0])); // (the same bytes, but each call's own id)
        assert.ok(typeof a.call === "string" && a.call.endsWith(":" + (runs.indexOf(a) + 1)));
      }
      assert.deepEqual(sent.find(([name]) => name === "notes_add")?.[1], { description: "its own" });
      const inputs = recs
        .filter((r) => r.tool === "executor_run")
        .map((r) => (r.input as Record<string, unknown>)[DESCRIBED]);
      assert.deepEqual(inputs, [undefined, "Say hello", "", "x".repeat(5000)]); // (the record keeps what the program gave)
    },
  );
});

describe("told.ts, exec.ts: a program's description, the user's, never the program's", () => {
  it("is galaxia_exec's own argument, not required, as Bash's", () => {
    const tool = AG_TOOLS.find((t) => t.name === EXEC);
    assert.deepEqual(Object.keys(tool?.inputSchema.properties ?? {}), ["code", "description", "timeout"]);
    assert.deepEqual(tool?.inputSchema.required, ["code"]);
    assert.match(tool?.description ?? "", /Give it a description, .* Chat shows it as the program's line\./);
  });

  it(
    "never changes what runs: the program started with its code and tools alone, the same with it, without it, " +
      "empty or long",
    { skip },
    async () => {
      const starts: string[] = []; // (each job's first line: its start, exec.ts's module doc)
      const watched = Object.create(jobs) as Jobs; // (the supervisor's jobs, each program's start line kept)
      Object.assign(watched, {
        talk: async (argv: readonly string[], o: Parameters<NonNullable<Jobs["talk"]>>[1]) => {
          const job = await jobs.talk(argv, o);
          const write = job.io.write.bind(job.io) as (chunk: unknown, ...rest: unknown[]) => boolean;
          let first = true;
          job.io.write = ((chunk: unknown, ...rest: unknown[]) => {
            if (first) starts.push(String(chunk));
            first = false;
            return write(chunk, ...rest);
          }) as typeof job.io.write;
          return job;
        },
      });
      const call: Caller = async () => ({ content: [{ type: "text", text: "ok" }], isError: false });
      const code = "import sys\nprint(sys.argv[1:], [k for k in globals() if 'descr' in k.lower()])";
      const programs = new Programs({ jobs: watched });
      const answers: string[] = [];
      for (const said of [undefined, "Read the notes", "", "x".repeat(5000)]) {
        const got = await programs.run("c1", said === undefined ? { code } : { code, description: said }, [], call);
        assert.equal(got.isError, false, JSON.stringify(got));
        answers.push(text(got));
      }
      assert.equal(starts.length, 4);
      for (const s of starts) {
        assert.equal(s, starts[0]); // (the same bytes)
        // (`image`: the platform's limit on an image shown, the same for every program -- galaxia.show shrinks one past it)
        assert.deepEqual(Object.keys((JSON.parse(s) as { start: object }).start), ["code", "tools", "image"]);
      }
      assert.deepEqual(answers, Array(4).fill(answers[0]));
    },
  );
});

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
        "m = galaxia.machine",
        "m.run('npm test', background=True, waited_on=True, description='Run the tests')",
        "m.run('npm run serve', background=True, waited_on=False)",
        "m.run('make\\n  all', background=True)",
        "m.run('true')",
        "m.run('sleep 200', timeout=1)",
        "galaxia.app('notes').add('x')",
        "try:\n    m.run('false', background=True)\nexcept galaxia.ToolError:\n    pass",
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

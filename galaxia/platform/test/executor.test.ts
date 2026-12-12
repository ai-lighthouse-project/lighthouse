// The executor rule (DESIGN.md, step 23, 6; step 25) on fake parts: which window runs an agent's machine tools -- its
// own executor window, else its task's executor window that is no agent's own, else its own Local executor at its
// folder (relationships/' serving.ts, and access.ts's "your executor") -- an executor's tools offered to no agent by
// name, called through the agent's MCP server all the same (agents/tools.ts, through connections/mcp/), the executor an
// agent is given at launch, a new agent's own opened, and edits.check (files/).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { parseManifest, type Manifest } from "@galaxia/protocol";
import { parse as parseToml } from "smol-toml";
import { Access, EXECUTOR_WHY } from "../src/relationships/access/access.ts";
import {
  executorOf,
  heldExecutor,
  LOCAL_EXECUTOR,
  Serving,
  type ServingParts,
} from "../src/relationships/access/serving.ts";
import type { Agents } from "../src/relationships/agent_calls.ts";
import type { GroupTasks, Tasks } from "../src/relationships/tasks.ts";
import type { Host } from "../src/interfaces/relationships.ts";
import type { AppPlaces, Caller, Instance, ToolResult } from "../src/interfaces/apps.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { APPS_SERVER, type AgentToolsParts, type Row } from "../src/interfaces/agents.ts";
import { executorsOf, forAgents, isExecutorTool } from "../src/apps/for_agents.ts";
import { handle, Listings } from "../src/connections/mcp/mcp.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { answers } from "../src/files/calls.ts";
import { checkedInsert } from "../src/apps/events.ts";
import { Apps } from "../src/apps/apps.ts";
import { Messenger } from "../src/apps/own_agents.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
/** The checkout's root (apps/executor's manifest read from it). */
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");

const tool = (name: string) => ({
  name,
  description: `${name}.`,
  input_schema: { type: "object", properties: {} },
  handled_by: "backend",
});
const app = (name: string, more: Record<string, unknown> = {}): Manifest =>
  ({
    name,
    label: name[0].toUpperCase() + name.slice(1),
    description: "",
    instructions: "",
    access: "task",
    slot: "panel",
    tools: [tool("add")],
    agent: { offered: false, name: "" },
    capabilities: { edit_guard: false },
    links: [],
    executor: false,
    ...more,
  }) as unknown as Manifest;
const EXECUTOR = app(LOCAL_EXECUTOR, { executor: true, tools: [tool("run"), tool("read")] });
const BOOK = app("book");

const inst = (id: string, appName: string, folder: string, agent?: string): Instance => ({
  id,
  app: appName,
  gatherer: "g",
  folder,
  title: "",
  data: {},
  name: "",
  ...(agent ? { agent } : {}),
});

/** The home: the Local executor open at /w (l1) and at /t (t1, in task 1, with c1 and a book), task 2 (c2) with no
 * executor; c3 in no task, at /w; c4 in no task, at /elsewhere; c5 and c6 in task 1 too, each with its own executor
 * at /t there (o5, o6: step 25); c8's own at /u (o8), c7 at /u in no task. */
function home(o: { windows?: Instance[]; noLocal?: boolean } = {}) {
  const windows = o.windows ?? [
    inst("l1", LOCAL_EXECUTOR, "/w"),
    inst("t1", LOCAL_EXECUTOR, "/t"),
    inst("b1", "book", "/t"),
    inst("o5", LOCAL_EXECUTOR, "/t", "c5"),
    inst("o6", LOCAL_EXECUTOR, "/t", "c6"),
    inst("o8", LOCAL_EXECUTOR, "/u", "c8"),
  ];
  const manifests = new Map((o.noLocal ? [BOOK] : [EXECUTOR, BOOK]).map((m) => [m.name, m]));
  const known: GroupTasks = {
    tasks: [
      { id: 1, name: "" },
      { id: 2, name: "" },
    ],
    tasked: { c1: 1, "app:t1": 1, "app:b1": 1, c2: 2, c5: 1, "app:o5": 1, c6: 1, "app:o6": 1 },
  };
  const host = {
    app: (name: string) => manifests.get(name) ?? null,
    held: (id: string) => windows.find((w) => w.id === id),
    heldOf: (group: string) => windows.filter((w) => w.gatherer === group).map((w) => [w, []]),
    instancesOf: async (group: string, which: string | null = null) =>
      windows.filter((w) => w.gatherer === group && (which === null || w.app === which)),
  } as unknown as Host;
  const opened: string[] = [];
  const linked: string[] = [];
  const sp: ServingParts = {
    usable: async () => [],
    shown: (i) => `${manifests.get(i.app)?.label} (id ${i.id})`,
    instancesOf: async (g, which) => host.instancesOf(g, which),
    reusable: async () => null,
    open: async (a, _g, folder, _args, by, agent = null, machine = null) => {
      opened.push(`${a} ${folder} ${by}${agent ? ` for ${agent}` : ""}${machine ? ` on ${machine}` : ""}`);
      const made = inst(`n${opened.length}`, a, folder ?? "", agent ?? undefined);
      windows.push(made);
      return made;
    },
    onTask: () => "join",
    host: () => host,
    tasksOf: () => known,
    link: async (g, instance, channel) => {
      linked.push(`${g} ${instance} ${channel}`);
      return true;
    },
  };
  return { host, known, sp, serving: new Serving(sp), opened, linked, manifests, windows };
}

describe("files_open", () => {
  const files = app("files", { access: "group", tools: [tool("open")] });
  const actor = { session_id: "c1", gatherer: "g", cwd: "/local", harness: "codex" };
  const remote = (id: string, name: string, folder: string, owner?: string) => ({
    ...inst(id, name, folder, owner),
    machine: "vm1",
  });

  it("uses the executor's machine and cwd even with a local Files panel in the task", async () => {
    const local = inst("here", "files", "/local");
    const there = remote("there", "files", "/remote");
    const h = home({ windows: [local, there, remote("ex", LOCAL_EXECUTOR, "/remote/project", "c1")] });
    h.sp.usable = async () => [
      [local, "its task"],
      [there, "other"],
    ];
    const [, , picked, args] = await h.serving.resolve([files], actor, "files_open", {
      path: "src/a.py",
      line: 3,
    });
    assert.equal(picked, there);
    assert.deepEqual(args, { path: "/remote/project/src/a.py", line: 3 });
    assert.deepEqual(h.opened, []);
  });

  it("respects an explicit machine and refuses a mismatched instance and a cross-machine relative path", async () => {
    const here = inst("here", "files", "/local");
    const elsewhere = remote("other", "files", "/different");
    const h = home({ windows: [here, elsewhere] });
    h.sp.usable = async () => [
      [here, "its task"],
      [elsewhere, "other"],
    ];
    const [, , , args] = await h.serving.resolve([files], actor, "files_open", { machine: "vm1", path: "/remote/a" });
    assert.deepEqual(args, { path: "/remote/a" });
    assert.deepEqual(h.opened, ["files /remote c1 on vm1"]);
    await assert.rejects(
      h.serving.resolve([files], actor, "files_open", { instance: "here", machine: "vm1", path: "/remote/a" }),
      /instance is on a different machine/,
    );
    await assert.rejects(
      h.serving.resolve([files], actor, "files_open", { machine: "vm1", path: "a" }),
      /absolute path on the other machine/,
    );
  });
});

const ROWS: Row[] = [
  { session_id: "c1", gatherer: "g", cwd: "/t", harness: "claude" },
  { session_id: "c2", gatherer: "g", cwd: "/w", harness: "claude" },
  { session_id: "c3", gatherer: "g", cwd: "/w", harness: "codex" },
  { session_id: "c4", gatherer: "g", cwd: "/elsewhere", harness: "claude" },
  { session_id: "c5", gatherer: "g", cwd: "/t", harness: "claude" },
  { session_id: "c6", gatherer: "g", cwd: "/t", harness: "codex" },
  { session_id: "c7", gatherer: "g", cwd: "/u", harness: "claude" },
  { session_id: "c9", started_as: "c8", gatherer: "g", cwd: "/u", harness: "codex" }, // (known by its first id too)
];

function gateway(h: ReturnType<typeof home>) {
  const calls: [string, string, string, Record<string, unknown>, Caller][] = [];
  const p: AgentToolsParts = {
    forAgents: () => forAgents(h.manifests, () => true),
    executors: () => executorsOf(h.manifests),
    isExecutorTool: (name) => isExecutorTool(name, executorsOf(h.manifests)),
    usable: async () => [],
    shown: h.sp.shown,
    offered: (on, g, channels, head) => h.serving.offered(on, g, channels, head),
    resolve: (on, row, name, given) => h.serving.resolve(on, row, name, given),
    executorApp: (executors, row) => h.serving.executorApp(executors, row),
    machine: (executors, row, name, given, assignedOnly) =>
      h.serving.machine(executors, row, name, given, assignedOnly),
    call: async (a, i, t, args, caller): Promise<ToolResult> => {
      calls.push([a, i.id, t, args, caller]);
      return { content: [{ type: "text", text: `${a}_${t} on ${i.id}` }], isError: false };
    },
    tasks: () => h.known,
    treeText: async () => "",
    agentCalls: () => ({ calls: [], types: {} }),
    ask: async () => null,
    marked: (row) => row,
  };
  const g = new AgentTools(p);
  g.origin = "http://127.0.0.1:4999";
  return { g, calls };
}
const text = (r: ToolResult) => (r.content[0] as { text: string }).text;

describe("the executor rule (serving.ts)", () => {
  it("picks the agent's own executor window, else its task's that is no agent's own, else its Local one, else none", () => {
    const { host, known } = home();
    const at = (row: Row, local = true) => heldExecutor(host, row, known, local)?.id ?? null;
    assert.equal(at(ROWS[0]), "t1"); // its task's (not o5 or o6: theirs)
    assert.equal(at(ROWS[1]), "l1"); // a task with none: its own Local one, at its folder
    assert.equal(at(ROWS[2]), "l1"); // in no task
    assert.equal(at(ROWS[3]), null); // none open at its folder
    assert.equal(at(ROWS[1], false), null); // (its own and its task's alone)
    assert.equal(at(ROWS[4]), "o5"); // two agents of one task: each its own
    assert.equal(at(ROWS[5]), "o6");
    assert.equal(at(ROWS[4], false), "o5");
    assert.equal(at(ROWS[6]), null); // c8's own at its folder is not its Local one
    assert.equal(at(ROWS[7]), "o8"); // its own by the id it was started under
    const [a, b, c] = [inst("x", "book", "/w"), inst("y", "executor", "/w"), inst("z", "executor", "/w", "c9")];
    const isExecutor = (name: string) => name === "executor";
    assert.equal(executorOf(null, [a, c, b], isExecutor, null), b);
    assert.equal(executorOf(null, [a, c], isExecutor, b), b);
    assert.equal(executorOf(c, [a, b], isExecutor, null), c);
  });

  it("lets an agent use its own Local executor, and no other agent's (access.ts)", () => {
    const { host, known } = home();
    const tasks = { of: () => known } as unknown as Tasks;
    const access = new Access(
      () => host,
      tasks,
      {} as Agents,
      (row, k) => heldExecutor(host, row, k),
    );
    const [l1, t1] = [host.held("l1") as Instance, host.held("t1") as Instance];
    assert.equal(access.why(ROWS[2], l1), EXECUTOR_WHY);
    assert.equal(access.why(ROWS[0], t1), "your app"); // (an app's own agent: the record of the two, step 44)
    assert.equal(access.why(ROWS[0], l1), null); // its task has one: not its
    assert.equal(access.why(ROWS[3], l1), null); // another folder's
    const o8 = host.held("o8") as Instance;
    assert.equal(access.why(ROWS[7], o8), EXECUTOR_WHY); // its own, in no task of its
    assert.equal(access.why(ROWS[6], o8), null); // another agent's own
  });
});

describe("an executor's tools (agents/tools.ts)", () => {
  it("are offered to none by name, and called all the same: each to the agent's executor", async () => {
    const h = home();
    const { g, calls } = gateway(h);
    assert.deepEqual(
      g.on().map((m) => m.name),
      ["book"],
    );
    assert.ok(!(await g.tools("g", ["c1"], true)).some((t) => t.name.startsWith("executor_")));
    assert.ok(!g.instructions().includes("Executor"));
    assert.ok(g.isMachine("executor_run") && !g.isMachine("executor_nope") && !g.isMachine("book_add"));
    assert.equal(
      text(await g.call(ROWS, "c1", "executor_run", { command: "ls", instance: "l1" })),
      "executor_run on t1",
    );
    assert.deepEqual(calls[0][3], { command: "ls" }); // (`instance` not its to give: the rule's)
    assert.equal(text(await g.call(ROWS, "c3", "executor_read", { path: "/w/a" })), "executor_read on l1");
    assert.equal(text(await g.call(ROWS, "c4", "executor_run", {})), "executor_run on n1"); // its Local one opened
    assert.deepEqual(h.opened, ["executor /elsewhere c4"]);
    assert.equal(text(await g.call(ROWS, "c5", "executor_run", {})), "executor_run on o5"); // each its own
    assert.equal(text(await g.call(ROWS, "c6", "executor_run", {})), "executor_run on o6");
    const refused = await g.call(ROWS, "c1", "executor_nope", {});
    assert.equal(refused.isError, true);
  });

  it("through the agent's MCP server, though it lists none", async () => {
    const listings = new Listings(() => 0);
    const served = {
      tools: [],
      call: (name: string) => ({ content: [{ type: "text", text: name }] }),
      unlisted: (name: string) => name === "executor_run",
    };
    const ask = (name: string) =>
      handle(
        Buffer.from(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: {} } })),
        served,
        listings,
      );
    assert.deepEqual((await ask("executor_run"))[1], {
      jsonrpc: "2.0",
      id: 1,
      result: { content: [{ type: "text", text: "executor_run" }] },
    });
    assert.equal(((await ask("executor_read"))[1] as { error: { code: number } }).error.code, -32602);
  });

  it("gives an agent an executor at launch when it has its own, or its task has one", async () => {
    const { g } = gateway(home());
    const given = { server: APPS_SERVER, prefix: "executor_" };
    assert.deepEqual((await g.launchKit(ROWS[0])).executor, given); // its task's
    assert.deepEqual((await g.launchKit(ROWS[4])).executor, given); // its own
    assert.deepEqual((await g.launchKit(ROWS[7])).executor, given);
    assert.equal((await g.launchKit(ROWS[1])).executor, undefined); // neither: started before, its harness's own
    assert.equal((await g.launchKit(ROWS[2])).executor, undefined); // (a Local one at its folder all the same)
  });

  it("opens a new agent's own executor at its folder, for it alone, in no task (openOwn; step 44)", async () => {
    const h = home();
    const own = await h.serving.openOwn(ROWS[3]);
    assert.deepEqual([own?.folder, own?.agent], ["/elsewhere", "c4"]);
    assert.deepEqual(h.opened, ["executor /elsewhere c4 for c4"]);
    assert.deepEqual(h.linked, []); // (in no task: its `agent` says whose it is)
    assert.equal(heldExecutor(h.host, ROWS[3], h.known)?.id, "n1");
    assert.deepEqual((await gateway(h).g.launchKit(ROWS[3])).executor, { server: APPS_SERVER, prefix: "executor_" });
    assert.equal(await h.serving.openOwn({ ...ROWS[3], cwd: "" }), null); // no folder
    await h.serving.openOwn(ROWS[6], { machine: "vm", folder: "/far" }); // (where another start says: step 26's)
    assert.equal(h.opened.at(-1), "executor /far c7 for c7 on vm");
    assert.equal(await home({ noLocal: true }).serving.openOwn(ROWS[3]), null); // no Local executor found
  });
});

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
    assert.deepEqual(asked, ["g c1 /w/a.tex", "g c1 /w/a.py"]);
  });
});

describe("an executor's file_touched (apps/events.ts)", () => {
  it("goes into its caller's channel, its id as it gives it; refused without a channel, or from an app no executor", async () => {
    const touched = {
      type: "file_touched",
      id: "file_touched:c9:read:/w/a.py",
      payload: { call: "c9", path: "/w/a.py", how: "read", checked: true, named: true, detail: {} },
      properties: { call_id: "c9" },
    };
    const i = { id: "e1e1e1e1e1e1e1e1", app: "executor", gatherer: "g", folder: "/w", title: "", data: {}, name: "" };
    const ex = app("executor", { executor: true, events: [], capabilities: { context: true } });
    const [out, types] = await checkedInsert(
      ex,
      i,
      [touched],
      "c1",
      async () => true,
      () => 1,
    );
    assert.equal(out[0].id, "file_touched:c9:read:/w/a.py");
    assert.deepEqual(out[0].properties, { call_id: "c9", app: "executor", instance: i.id });
    assert.deepEqual(types, []); // (its type the agent layer's: none declared here)
    await assert.rejects(
      checkedInsert(
        ex,
        i,
        [touched],
        null,
        async () => true,
        () => 1,
      ),
      /the channel of the agent/,
    );
    const book = app("book", { events: [], capabilities: { context: true } });
    await assert.rejects(
      checkedInsert(
        book,
        i,
        [touched],
        "c1",
        async () => true,
        () => 1,
      ),
      /not an event type book/,
    );
  });
});

describe("an executor's note of a command's end (apps/apps.ts, own_agents.ts)", () => {
  const MANIFEST = parseManifest(
    parseToml(fs.readFileSync(path.join(ROOT, "apps", "executor", "app.toml"), "utf8")) as Record<string, unknown>,
  );
  const NOTE =
    '(From the executor: background command) Background command "sleep 3" completed (exit code 0, after 3 s; ' +
    "executor command executor-1): read its output to see what it printed.";

  /** The agent layer as the Messenger asks it: `started` (its session is the platform's), its state's `code`, and
   * whether its terminal takes a message; each call kept. */
  function agentsOf(o: { started?: boolean; code?: string; takes?: boolean }) {
    const asked: [string, Record<string, unknown>][] = [];
    const agents: AgentCalls = {
      call: async (op: string, args: Record<string, unknown> = {}) => {
        asked.push([op, args]);
        if (op === "session") {
          if (o.started === false) throw Object.assign(new Error("no such session"), { kind: "not_found" });
          return { session_id: args.agent };
        }
        if (op === "agent_now") return { agent: args.agent, code: o.code ?? "idle" };
        if (op === "send") {
          if (o.takes === false) throw Object.assign(new Error("its box holds text"), { details: { box: "holds" } });
          return { queued: false };
        }
        return null;
      },
      feed: async () => ({}) as never,
    };
    return { agents, asked };
  }

  it("wakes an agent whose turn is over -- idle, its own background work running, cut off -- and no other", async () => {
    for (const code of ["idle", "background", "stopped"]) {
      const { agents, asked } = agentsOf({ code });
      assert.equal(
        await new Messenger(agents, {} as never, () => ({}) as never).wake("g", "c1", "hi", "executor"),
        true,
      );
      assert.deepEqual(asked.at(-1), [
        "send",
        { agent: "c1", text: "hi", sender: "executor", said: {}, group: null, fullscreen: null },
      ]);
      assert.deepEqual(asked[1], ["agent_now", { agent: "c1", group: "g" }]);
    }
    for (const code of ["running", "asking", "starting", "closed", "failed", "error"]) {
      const { agents, asked } = agentsOf({ code });
      assert.equal(
        await new Messenger(agents, {} as never, () => ({}) as never).wake("g", "c1", "hi", "executor"),
        false,
      );
      assert.ok(!asked.some(([op]) => op === "send"), code);
    }
    const notHere = agentsOf({ started: false }); // (never taken in to be woken)
    assert.equal(
      await new Messenger(notHere.agents, {} as never, () => ({}) as never).wake("g", "c9", "hi", "x"),
      false,
    );
    assert.deepEqual(
      notHere.asked.map(([op]) => op),
      ["session"],
    );
    const busy = agentsOf({ takes: false });
    assert.equal(await new Messenger(busy.agents, {} as never, () => ({}) as never).wake("g", "c1", "hi", "x"), false);
  });

  it("is the message that starts an idle agent's turn, not a note too; to one at work, a note as before", async () => {
    const i = { id: "e1e1e1e1e1e1e1e1", app: "executor", gatherer: "g", folder: "/w", title: "", data: {}, name: "" };
    const SAID = {
      kind: "command_ended",
      fields: { command: "sleep 3", how: "Finished", code: 0, result: "exit 0 after 3 s" },
    };
    const note = {
      type: "context_stream",
      payload: { stream: "Executor", author: "executor", text: NOTE, said: SAID },
    };
    const ran = { type: "executor.ran", payload: { id: "executor-1", code: 0 }, properties: { call: "b1" } };
    for (const [code, woken] of [
      ["idle", true],
      ["running", false],
    ] as const) {
      const { agents, asked } = agentsOf({ code });
      const host = new Apps({
        home: new Home(fs.mkdtempSync(path.join(TMP, "gx-wake-"))),
        clock: new Clock(),
        installed: {
          found: () => ({ apps: new Map([["executor", MANIFEST]]), broken: new Map() }),
          firstParty: () => true,
          origin: () => "path",
        },
        agents,
        log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
        store: new Store(path.join(fs.mkdtempSync(path.join(TMP, "gx-wake-db-")), "galaxia.db"), open),
        serve: async () => null,
        callsServed: () => [],
        origin: () => null,
      });
      host.places = { get: () => i, agentsOf: () => ["c1"] } as unknown as AppPlaces;
      const written: Record<string, unknown>[] = [];
      host.write = (_g, _props, events) => void written.push(...events);
      await host.insert("executor", i, [ran], "c1");
      await host.insert("executor", i, [note], "c1");
      const sent = asked.filter(([op]) => op === "send").map(([, a]) => a);
      assert.deepEqual(
        written.map((e) => e.type),
        woken ? ["executor.ran"] : ["executor.ran", "context_stream"],
      );
      assert.deepEqual(
        sent,
        woken ? [{ agent: "c1", text: NOTE, sender: "executor", said: SAID, group: null, fullscreen: null }] : [],
      );
      await host.close();
    }
  });

  it("(1.10) is the executor's own message: its kind declared, drawn as a notice", () => {
    assert.deepEqual(
      MANIFEST.messages.map((x) => [x.kind, x.shape]),
      [["command_ended", "notice"]],
    );
    assert.ok(MANIFEST.messages[0].line.includes("{command}"));
  });

  it("is shown as the executor's: its [asked] reads who it is from and its words", () => {
    const m = NOTE.match(new RegExp(MANIFEST.asked.pattern));
    assert.ok(NOTE.includes(MANIFEST.asked.when));
    assert.equal(m?.[2], "background command");
    assert.ok(m?.[1].startsWith('Background command "sleep 3" completed'));
  });
});

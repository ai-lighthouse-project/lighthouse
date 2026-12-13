// `[agents] machine_tools = "native"` (DESIGN.md, "Step 33", 33.6), the platform's part: a launch kit says whether an
// agent's executor is on the machine its run is on (AgentAPI 11.10: Executor's `same_machine`); an agent launched with
// its harness's own machine tools (its MCP server's `?machine_tools=native`) is told of galaxia_exec with no
// galaxia.machine and its programs are given none; and one whose executor moves to another machine is ended once idle,
// to start again without its own tools.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { NATIVE_RETRY, answers as executorAnswers, putAwayOnceIdle } from "../src/agents/executors.ts";
import { EXEC } from "../src/agents/exec.ts";
import { execDescription } from "../src/agents/told.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import type { AgentsParts, Row } from "../src/interfaces/agents.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { app, inst, OPEN_RUNS, parts, req, ROWS } from "./agent_tools_parts.ts";

const its = (name: string) => ({ name, description: `${name}.`, input_schema: { type: "object", properties: {} } });
const EXECUTOR = app("executor", { executor: true, tools: [its("run"), its("read")] });

describe("native machine tools: the launch kit's same_machine", () => {
  const kit = async (row: Row, window: Parameters<typeof inst>[2], elsewhere = false) => {
    const { p } = parts({ rows: ROWS, apps: [app("book"), EXECUTOR] });
    p.executorWindow = async () => inst("x1", "executor", { agent: "c1", ...window });
    p.elsewhere = () => elsewhere;
    const g = new AgentTools(p);
    g.origin = "http://127.0.0.1:4999";
    return (await g.launchKit(row)).executor;
  };

  it("says an executor on the home's own machine is on the machine of a run there, and one on another is not", async () => {
    assert.deepEqual(await kit(ROWS[0], {}), { server: "ag-apps", prefix: "executor_", same_machine: true });
    assert.deepEqual(await kit(ROWS[0], { machine: "local" }), {
      server: "ag-apps",
      prefix: "executor_",
      same_machine: true,
    });
    assert.deepEqual(await kit(ROWS[0], { machine: "vm" }), { server: "ag-apps", prefix: "executor_" });
  });

  it("a client's run: the same machine only where its executor is on that client; never another Galaxia instance's", async () => {
    const there = { ...ROWS[0], machine: "laptop" };
    assert.equal((await kit(there, { machine: "laptop" }))?.same_machine, true);
    assert.equal((await kit(there, {}))?.same_machine, undefined);
    assert.equal((await kit(there, { machine: "vm" }))?.same_machine, undefined);
    assert.equal((await kit(ROWS[0], {}, true))?.same_machine, undefined);
  });

  it("parts that name no window (before 11.10's): the executor as before, nothing said of its machine", async () => {
    const { p } = parts({ rows: ROWS, apps: [EXECUTOR] });
    p.executorApp = async () => "executor";
    const g = new AgentTools(p);
    g.origin = "http://127.0.0.1:4999";
    assert.deepEqual((await g.launchKit(ROWS[0])).executor, { server: "ag-apps", prefix: "executor_" });
  });
});

describe("native machine tools: galaxia_exec with no galaxia.machine", () => {
  it("tells of galaxia_exec without its machine's tools, and gives its programs none", async () => {
    const { p } = parts({ rows: ROWS, apps: [app("book"), EXECUTOR] });
    const g = new AgentTools(p);
    const described = async (native: boolean) =>
      (await g.tools("g", ["c1"], false, [], false, native)).find((t) => t.name === EXEC)?.description ?? "";
    assert.equal(await described(false), execDescription());
    assert.match(await described(false), /galaxia\.machine\.<tool>/);
    assert.equal(await described(true), execDescription(false));
    assert.doesNotMatch(await described(true), /galaxia\.machine|galaxia\.show|your executor/);
    assert.match(await described(true), /galaxia\.app\("<app>"\)/); // (its apps' tools, as ever)
    const kinds = async (native: boolean) => (await g.programTools(ROWS[0], native)).map((t) => t.kind);
    assert.ok((await kinds(false)).includes("machine"));
    assert.ok(!(await kinds(true)).includes("machine"));
    assert.ok((await kinds(true)).includes("app"));
  });

  it("keeps who was launched so by its MCP server's requests: ?machine_tools=native, and no longer once without", async () => {
    const { p } = parts({ rows: ROWS, apps: [app("book"), EXECUTOR] });
    const g = new AgentTools(p);
    const gw = new AgentRoutes({ tools: g, sessions: () => p.sessions(), now: () => 77, runs: OPEN_RUNS });
    const listed = async (query: Record<string, string>) => {
      const got = await gw.mcp({ ...req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1"), query });
      const tools = (JSON.parse(got.body.toString()) as { result: { tools: { name: string; description: string }[] } })
        .result.tools;
      return tools.find((t) => t.name === EXEC)?.description ?? "";
    };
    assert.match(await listed({}), /galaxia\.machine/);
    assert.equal(g.native.has("c1"), false);
    assert.doesNotMatch(await listed({ machine_tools: "native" }), /galaxia\.machine/);
    assert.equal(g.native.has("c1"), true);
    await listed({});
    assert.equal(g.native.has("c1"), false);
  });
});

describe("native machine tools: an executor moved to another machine", () => {
  function moving(o: { native?: boolean; machine?: string; busy?: number } = {}) {
    const asked: [string, Row][] = [];
    const said: string[] = [];
    let busy = o.busy ?? 0;
    let native = o.native ?? true;
    const p = {
      agents: {
        call: async (op: string, args: Row = {}) => {
          asked.push([op, args]);
          if (op === "session")
            return { session_id: "c1", gatherer: "g", cwd: "/w", ...(o.machine ? { machine: o.machine } : {}) };
          if (op === "put_away") return busy-- <= 0;
          throw new Error(`no ${op} here`);
        },
      },
      say: (line: string) => void said.push(line),
      keepsOwnTools: () => native,
      moveExecutor: async (_row: Row, where: { machine: string | null; folder: string }) => ({
        id: "x2",
        app: "executor",
        gatherer: "g",
        folder: where.folder,
        agent: "c1",
        ...(where.machine ? { machine: where.machine } : {}),
      }),
    } as unknown as AgentsParts;
    const move = (machine: string) =>
      Promise.resolve(
        executorAnswers(p)["agents.executor"]({} as CallContext, { group: "g", channel: "c1", machine, folder: "/w" }),
      );
    const putAway = () => asked.filter(([op]) => op === "put_away");
    return { p, move, putAway, said, launchedAgain: () => (native = false) };
  }
  const settled = () => new Promise((done) => setImmediate(done));

  it("ends an agent that keeps its own tools, kept, once its executor is on another machine than its run", async () => {
    const { move, putAway, said } = moving();
    await move("local");
    await settled();
    assert.deepEqual(putAway(), []); // (still on its own machine)
    await move("vm");
    await settled();
    assert.equal(putAway().length, 1);
    assert.equal(putAway()[0][1].agent, "c1");
    assert.ok(Number(putAway()[0][1].unused_since) > Date.now() / 1000); // (only a turn in flight keeps it)
    assert.match(said[0], /c1: its executor moved to another machine/);
  });

  it("leaves alone one that reaches its machine through its executor, and a client's run whose executor joins it", async () => {
    const plain = moving({ native: false });
    await plain.move("vm");
    await settled();
    assert.deepEqual(plain.putAway(), []);
    const client = moving({ machine: "laptop" });
    await client.move("laptop");
    await settled();
    assert.deepEqual(client.putAway(), []);
    await client.move("local"); // (the home's: another than its client)
    await settled();
    assert.equal(client.putAway().length, 1);
  });

  it("asks again while its turn is in flight, until it is ended or launched again without its own tools", async () => {
    const waits: number[] = [];
    const wait = async (ms: number) => void waits.push(ms);
    const session = { session_id: "c1", gatherer: "g" };
    const busy = moving({ busy: 2 });
    assert.equal(await putAwayOnceIdle(busy.p, session, wait), true);
    assert.equal(busy.putAway().length, 3);
    assert.deepEqual(waits, [NATIVE_RETRY.ms, NATIVE_RETRY.ms]);
    const again = moving({ busy: 5 });
    let n = 0;
    assert.equal(await putAwayOnceIdle(again.p, session, async () => void (++n === 2 && again.launchedAgain())), false);
    assert.equal(again.putAway().length, 2);
  });
});

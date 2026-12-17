// `[agents] machine_tools = "native"` (DESIGN.md, "Step 33", 33.6), the platform's part: a launch kit says whether an
// agent's executor is on the machine its run is on (AgentAPI 11.10: Executor's `same_machine`); an agent launched with
// its harness's own machine tools (its MCP server's `?machine_tools=native`) is told of lighthouse_exec with no
// lighthouse.machine and its programs are given none; and one whose executor moves to another machine is ended once idle,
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

  it("a client's run: the same machine only where its executor is on that client; never another Lighthouse instance's", async () => {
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

describe("native machine tools: lighthouse_exec with no lighthouse.machine", () => {
  it("tells of lighthouse_exec without its machine's tools, and gives its programs none", async () => {
    const { p } = parts({ rows: ROWS, apps: [app("book"), EXECUTOR] });
    const g = new AgentTools(p);
    const described = async (native: boolean) =>
      (await g.tools("g", ["c1"], false, [], false, native)).find((t) => t.name === EXEC)?.description ?? "";
    assert.equal(await described(false), execDescription());
    assert.match(await described(false), /lighthouse\.machine\.<tool>/);
    assert.equal(await described(true), execDescription(false));
    assert.doesNotMatch(await described(true), /lighthouse\.machine|lighthouse\.show|your executor/);
    assert.match(await described(true), /lighthouse\.app\("<app>"\)/); // (its apps' tools, as ever)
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
    assert.equal(g.native.get("c1"), undefined); // (not heard from yet)
    assert.match(await listed({}), /lighthouse\.machine/);
    assert.equal(g.native.get("c1")?.native, false);
    assert.doesNotMatch(await listed({ machine_tools: "native" }), /lighthouse\.machine/);
    assert.equal(g.native.get("c1")?.native, true);
    assert.ok(Math.abs((g.native.get("c1")?.at ?? 0) - Date.now() / 1000) < 5); // (when: seconds)
    await listed({});
    assert.equal(g.native.get("c1")?.native, false);
  });
});

describe("native machine tools: an executor moved to another machine", () => {
  const START = 1797190000; // (its process's start, seconds: well before any move here)
  type Said = { native: boolean; at: number } | undefined;
  /** An agent c1 whose row is `row` (a process pid 41 started at START, idle), whose MCP requests said `said` (none:
   * nothing known), its executor where the last move put it. Its `put_away` answers as runner.py's does: false
   * mid-turn (`busy` askings), and for a process started, or typed into, at or after `unused_since`. */
  function moving(o: { said?: Said; machine?: string; busy?: number; row?: Row } = {}) {
    const asked: [string, Row][] = [];
    const said: string[] = [];
    const state = {
      said: ("said" in o ? o.said : { native: true, at: START + 1 }) as Said,
      row: { status: "idle", ended: 0, pid: 41, since: START, typed: START, ...(o.row ?? {}) } as Row,
      at: undefined as string | undefined,
      busy: o.busy ?? 0,
    };
    const p = {
      agents: {
        call: async (op: string, args: Row = {}) => {
          asked.push([op, args]);
          if (op === "session")
            return {
              session_id: "c1",
              gatherer: "g",
              cwd: "/w",
              ...(o.machine ? { machine: o.machine } : {}),
              ...state.row,
            };
          if (op === "put_away") {
            const before = Number(args.unused_since);
            if (state.busy-- > 0) return false;
            return Number(state.row.since) < before && Number(state.row.typed) < before;
          }
          throw new Error(`no ${op} here`);
        },
      },
      say: (line: string) => void said.push(line),
      keepsOwnTools: () => state.said,
      executorFor: async () => ({ id: "x2", app: "executor", ...(state.at ? { machine: state.at } : {}) }),
      moveExecutor: async (_row: Row, where: { machine: string | null; folder: string }) => {
        state.at = where.machine ?? undefined;
        const window = { id: "x2", app: "executor", gatherer: "g", folder: where.folder, agent: "c1" };
        return where.machine ? { ...window, machine: where.machine } : window;
      },
    } as unknown as AgentsParts;
    const move = async (machine: string) => {
      const a = { group: "g", channel: "c1", machine, folder: "/w" };
      await executorAnswers(p)["agents.executor"]({} as CallContext, a);
      await new Promise((done) => setImmediate(done));
    };
    const putAway = () => asked.filter(([op]) => op === "put_away");
    const row = async () => (await p.agents.call("session", { agent: "c1" })) as Row;
    return { p, move, putAway, said, state, row };
  }
  const now = () => Date.now() / 1000;

  it("ends an agent that keeps its own tools, kept, once its executor is on another machine than its run", async () => {
    const { move, putAway, said } = moving();
    await move("local");
    assert.deepEqual(putAway(), []); // (still on its own machine)
    const before = now();
    await move("vm");
    assert.equal(putAway().length, 1);
    assert.equal(putAway()[0][1].agent, "c1");
    const cutoff = Number(putAway()[0][1].unused_since);
    assert.ok(cutoff >= before && cutoff <= now(), "a moment before the move was asked, never the future");
    assert.match(said[0], /c1: its executor moved to another machine/);
  });

  it("ends one too whose mode is not known: no request yet, none since a restart, or a run before's stale word", async () => {
    const unknown = moving({ said: undefined });
    await unknown.move("vm");
    assert.equal(unknown.putAway().length, 1, "taken as one that keeps its own tools");
    const stale = moving({ said: { native: false, at: START - 5 } }); // (said before this process started)
    await stale.move("vm");
    assert.equal(stale.putAway().length, 1, "a run before's word never speaks for this run");
    const noStart = moving({ said: { native: false, at: START + 1 }, row: { since: null, pid: null } });
    await noStart.move("vm");
    assert.equal(noStart.putAway().length, 1, "no start said: its word cannot be placed");
    // the Map the routes keep says nothing of an agent not heard from: undefined, never false
    const { p } = parts({ rows: ROWS, apps: [EXECUTOR] });
    assert.equal(new AgentTools(p).native.get("c1"), undefined);
  });

  it("leaves alone one that reaches its machine through its executor, one that does not run, and a client's own", async () => {
    const plain = moving({ said: { native: false, at: START + 1 } }); // (this run's own word)
    await plain.move("vm");
    assert.deepEqual(plain.putAway(), []);
    for (const row of [{ status: "stopped" }, { status: "failed" }, { status: "idle", ended: START + 9 }]) {
      const off = moving({ said: undefined, row });
      await off.move("vm");
      assert.deepEqual(off.putAway(), [], JSON.stringify(row)); // (its next launch is given its executor where it is)
    }
    const client = moving({ machine: "laptop" });
    await client.move("laptop");
    assert.deepEqual(client.putAway(), []);
    await client.move("local"); // (the home's: another than its client)
    assert.equal(client.putAway().length, 1);
  });

  it("asks again while its turn is in flight, each time with the one cutoff taken at the move", async () => {
    const waits: number[] = [];
    const busy = moving({ busy: 2 });
    busy.state.at = "vm";
    const cutoff = now();
    assert.equal(await putAwayOnceIdle(busy.p, await busy.row(), cutoff, async (ms) => void waits.push(ms)), true);
    assert.deepEqual(
      busy.putAway().map(([, a]) => a.unused_since),
      [cutoff, cutoff, cutoff],
    );
    assert.deepEqual(waits, [NATIVE_RETRY.ms, NATIVE_RETRY.ms]);
  });

  it("never ends a process started after the move, nor one its user typed into since", async () => {
    // typed into after the move, mid-turn: the agent layer's own check refuses every asking (no forced close)
    const typed = moving({ busy: 1 });
    typed.state.at = "vm";
    const cutoff = now();
    let n = 0;
    const typing = async () =>
      void (++n === 1
        ? (typed.state.row.typed = cutoff + 2)
        : n === 4 && (typed.state.said = { native: false, at: cutoff + 9 }));
    assert.equal(await putAwayOnceIdle(typed.p, await typed.row(), cutoff, typing), false);
    assert.ok(typed.putAway().length >= 3 && typed.said.length === 0, "asked, never ended");
    // replaced: its run over and another launched (another pid and start) between two askings -- not asked of again
    const replaced = moving({ said: undefined, busy: 99 });
    replaced.state.at = "vm";
    const old = await replaced.row();
    let k = 0;
    const relaunch = async () => void (++k === 2 && Object.assign(replaced.state.row, { pid: 77, since: cutoff + 3 }));
    assert.equal(await putAwayOnceIdle(replaced.p, old, cutoff, relaunch), false);
    assert.equal(replaced.putAway().length, 2);
    // and were it asked all the same (the same pid said), the fixed cutoff holds: started after it, not ended
    const late = moving({ said: undefined, row: { since: cutoff + 3 } });
    late.state.at = "vm";
    let j = 0;
    const stop = async () => void (++j === 2 && (late.state.said = { native: false, at: cutoff + 9 }));
    assert.equal(await putAwayOnceIdle(late.p, await late.row(), cutoff, stop), false);
    assert.equal(late.said.length, 0);
  });

  it("stops asking, nothing ended: this run's requests say its executor's tools, its run over, or moved back", async () => {
    const after = async (change: (s: ReturnType<typeof moving>["state"]) => void) => {
      const a = moving({ said: undefined, busy: 99 });
      a.state.at = "vm";
      let n = 0;
      const ended = await putAwayOnceIdle(a.p, await a.row(), now(), async () => void (++n === 2 && change(a.state)));
      return [ended, a.putAway().length];
    };
    assert.deepEqual(await after((s) => (s.said = { native: false, at: START + 50 })), [false, 2]);
    assert.deepEqual(await after((s) => Object.assign(s.row, { status: "stopped", ended: START + 60 })), [false, 2]);
    assert.deepEqual(await after((s) => Object.assign(s.row, { status: "failed" })), [false, 2]);
    assert.deepEqual(await after((s) => (s.at = undefined)), [false, 2]); // (moved back to its own machine)
    // moved away and straight back, before it was ever idle: never ended
    const back = moving({ busy: 99 });
    await back.move("vm");
    await back.move("local");
    const before = back.putAway().length;
    assert.equal(await putAwayOnceIdle(back.p, await back.row(), now(), async () => undefined), false);
    assert.equal(back.putAway().length, before);
  });
});

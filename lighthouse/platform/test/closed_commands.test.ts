// agents/closed_commands.ts: an agent closed for real has the commands it started in its executor stopped -- the
// executor asked `stop_agent` for its ids alone -- and Esc stops none; a refusal said, never thrown; none to stop,
// nothing said. Every close alike: the list's x asks AgentAPI's `stop` alone, and the agent layer's call back
// (relationships/callbacks.ts's `agent_closed`, 10.23) -- told of that close as of any other -- stops them.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { Calls } from "../src/agents/calls.ts";
import { stopCommandsOf } from "../src/agents/closed_commands.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { Instance, ToolResult } from "../src/interfaces/apps.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { Application, type Deps } from "../src/relationships/callbacks.ts";
import type { CallbackAnswer } from "../src/interfaces/services.ts";

type Row = Record<string, unknown>;

/** The platform's parts an agent's pane asks, its agent layer answering `calls` (anything else not found). */
function parts(o: { calls?: Record<string, (a: Row) => unknown> } = {}) {
  const said: string[] = [];
  const p = {
    saved: () => ({}),
    agents: {
      call: async (op: string, args: Row = {}) => {
        const fn = o.calls?.[op];
        if (!fn) throw Object.assign(new Error(`no ${op} here`), { name: "RpcError", kind: "not_found", details: {} });
        return fn(args);
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    home: {
      read: async () => ({}),
      watch: () => {
        throw new Error("no watch");
      },
      drop: () => undefined,
      timing: { keepalive: 15, coalesce: 0 },
    },
    coordinator: async () => ({ session_id: "coord" }),
    attached: () => [],
    instance: (b: Row) => ({ title: "", data: {}, name: "", folder: null, ...b }),
    apps: {
      sendAgent: async () => undefined,
      startAgent: async () => "new",
      messenger: { send: async () => undefined },
    },
    uploads: "/tmp",
    now: () => 1000,
    say: (line: string) => void said.push(line),
  } as unknown as AgentsParts;
  return { p, said };
}

function ctx(): CallContext {
  return {
    who: {
      name: "chat",
      manifest: { name: "chat", label: "chat", capabilities: { chat: true } },
      firstParty: true,
      instanced: true,
      serves: null,
    },
    instance: null,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  } as CallContext;
}

describe("an agent closed", () => {
  it("the list's x asks the agent layer's stop alone; Esc stops nothing", async () => {
    const stops: Row[] = [];
    const asked: [string, Row][] = [];
    const { p } = parts({
      calls: {
        session: () => ({ session_id: "a", started_as: "a0", gatherer: "g", cwd: "/w", terminal: true }),
        state: () => ({ code: "running" }),
        type: () => undefined,
        stop: (a) => stops.push(a),
      },
    });
    p.executorFor = async () => ({ id: "ex1" }) as Instance;
    p.callTool = async (_inst, tool, args) => (asked.push([tool, args]), { content: [], isError: false });
    const pane = new Pane(p);
    const calls = new Calls(p, pane).answers();
    assert.equal(await calls["agents.interrupt"](ctx(), { channel: "a" }), null);
    assert.equal(await calls["agents.close"](ctx(), { channel: "a" }), null); // (Chat's: the pane's, any agent)
    assert.deepEqual(stops, [{ agent: "a" }], "the x: AgentAPI's stop, once; Esc none");
    assert.deepEqual(asked, [], "its commands are the call back's to stop, not the x's");
  });

  it("stops the commands it started in its executor, its own alone; a refusal said; none to stop, nothing said", async () => {
    const row: Row = { session_id: "a", started_as: "a0", gatherer: "g", cwd: "/w", terminal: true };
    const asked: [string, Row][] = [];
    const { p, said } = parts({ calls: { session: () => row } });
    const window: Instance = { id: "ex1", app: "executor", gatherer: "g", folder: "/w", title: "", data: {}, name: "" };
    let answer: ToolResult = {
      content: [{ type: "text", text: '{"stopped": [{"id": "executor-1", "code": -15}]}' }],
      isError: false,
    };
    p.executorFor = async () => window;
    p.callTool = async (_inst, tool, args) => {
      asked.push([tool, args]);
      return answer;
    };
    assert.deepEqual(await stopCommandsOf(p, "a"), ["executor-1"]);
    assert.deepEqual(asked, [["stop_agent", { agents: ["a", "a0"] }]], "the agent's ids alone: no other's stopped");
    answer = { content: [{ type: "text", text: '{"stopped": []}' }], isError: false };
    assert.deepEqual(await stopCommandsOf(p, "a"), [], "its commands gone already");
    assert.deepEqual(said, [], "nothing to stop: nothing said");
    answer = { content: [{ type: "text", text: "the supervisor: gone" }], isError: true };
    assert.deepEqual(await stopCommandsOf(p, "a"), [], "a refusal: never thrown");
    assert.match(said.at(-1) ?? "", /a: its commands not stopped as it closed: the supervisor: gone/);
    p.executorFor = async () => null;
    asked.length = 0;
    assert.deepEqual(await stopCommandsOf(p, "a"), [], "no executor open: nothing asked");
    assert.deepEqual(asked, []);
    const { p: none, said: quiet } = parts({ calls: {} }); // (no session of the platform's: nothing, nothing said)
    assert.deepEqual(await stopCommandsOf(none, "x"), []);
    assert.deepEqual(quiet, []);
  });

  it("is told by the agent layer of every close alike, and stops them out of the call back's way", async () => {
    const closed: string[] = [];
    let done: () => void = () => {};
    const answered = (app: Application) => {
      let calls: Record<string, CallbackAnswer> = {};
      app.register({ answer: (_service, given) => void (calls = given) });
      return calls;
    };
    const back = answered(
      new Application({
        closed: (agent: string) => (closed.push(agent), new Promise<void>((r) => (done = r))), // (answered first)
      } as unknown as Deps),
    );
    assert.equal(await back.agent_closed({ group: "g", agent: "s1" }), null);
    assert.deepEqual(closed, ["s1"]);
    done();
    const without = answered(new Application({} as unknown as Deps)); // (none set: nothing more)
    assert.equal(await without.agent_closed({ group: "g", agent: "s1" }), null);
  });
});

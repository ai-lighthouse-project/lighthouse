// What agents ask of one another, as tools (DESIGN.md, "Step 26", 26.3: agents/actor_tools.ts, through agents/tools.ts
// and connections/mcp/), on the fake parts of agent_tools_parts.ts: each AgentAPI call open to agents a tool, from
// agent_api.json as the platform reads it, and none of the platform's alone; a call added to the definition a tool
// with no change; a call asked as its agent; a refusal the tool's error; a long wait bounded below the harnesses'
// limit; the server given with no app installed; an app's tool named as one of them left out.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { ABOUT, waitedMost } from "../src/agents/told.ts";
import { ACTOR, agentToolName, answerText, schemaOf, toolsOf, WAIT_MOST } from "../src/agents/actor_tools.ts";
import { AGENT_CALLS, agentCalls } from "../src/connections/services/agent_service.ts";
import CONTRACT from "../../agents/protocols/agent_api.json" with { type: "json" };
import { RpcError } from "../../utils/rpc/client.ts";
import { APPS_SERVER, type AgentCallsDefined, type Row } from "../src/interfaces/agents.ts";
import type { Req } from "../src/interfaces/http.ts";
import { app, OPEN_RUNS, parts, req, ROWS, text } from "./agent_tools_parts.ts";

/** A fake router keyed by path alone: a path's first route, or its POST (the MCP server's 405 to a GET is not it). */
function posted(m: string | readonly string[], path: string, routes: Map<string, unknown>): boolean {
  return !routes.has(path) || (typeof m === "string" ? [m] : m).includes("POST");
}

type Op = { callers?: string[]; for_agents?: string; params: { name: string; default?: unknown }[] };
const OPS = (CONTRACT as unknown as { ops: Record<string, Op> }).ops;
const TYPES = (CONTRACT as unknown as { types: AgentCallsDefined["types"] }).types;
const asked = (r: { inputSchema: unknown }) =>
  r.inputSchema as { properties: Record<string, unknown>; required?: string[] };

describe("actor_tools.ts: what agents ask of one another, as tools", () => {
  const open = Object.keys(OPS).filter((n) => Boolean(OPS[n].for_agents)); // (11.0: the calls an agent makes)
  const alone = Object.keys(OPS).filter((n) => !OPS[n].for_agents);

  it("lists each AgentAPI call open to agents, as agent_api.json defines it, and none of the platform's alone", async () => {
    assert.ok(
      ["actors_list", "actors_new", "actors_wait", "actors_close", "actors_send"].every((n) => open.includes(n)),
    );
    assert.ok(["actors_reach", "actors_find", "agents", "set_role", "sessions"].every((n) => alone.includes(n)));
    const g = new AgentTools(parts().p);
    for (const head of [false, true]) {
      const names = (await g.tools("g", ["c1"], head)).map((t) => t.name);
      // (each by its tool's name, agents_* for the call actors_*: DESIGN.md, "Agent, not actor")
      for (const n of open) assert.equal(names.filter((x) => x === agentToolName(n)).length, 1, n);
      for (const n of open) assert.ok(!names.includes(n) || n === agentToolName(n), n);
      for (const n of alone) assert.ok(!names.includes(n) && !names.includes(agentToolName(n)), n);
    }
    const toolParam = (n: string) => (n === "with_actors" ? "with_agents" : n);
    for (const t of g.actorTools()) {
      const op = OPS[t.name.replace(/^agents_/, "actors_")];
      assert.equal(t.description, op.for_agents); // what a model is told of it
      const params = op.params.map((x) => toolParam(x.name)).filter((n) => n !== ACTOR);
      assert.deepEqual(Object.keys(asked(t).properties), params, t.name); // `actor` the gateway's to fill
      const required = op.params.filter((x) => !("default" in x)).map((x) => toolParam(x.name));
      assert.deepEqual(asked(t).required ?? [], required, t.name);
    }
    assert.deepEqual(g.actorTools().find((t) => t.name === "agents_wait")?.inputSchema, {
      type: "object",
      properties: { refs: { type: "array", items: { type: "string" } }, seconds: { type: "number", default: 600 } },
      required: ["refs"],
    });
  });

  it("makes a call added to the definition a tool, with no change to the platform", () => {
    const defined = agentCalls({
      ops: {
        actors_later: {
          for_agents: " Something agents may ask later. ",
          callers: ["platform", "agent"],
          params: [
            { name: "how", type: "Driver" },
            { name: "who", type: { optional: "AgentId" }, default: null },
            { name: "counts", type: { map: "integer" }, default: {}, keyword: true },
            { name: "app", type: { list: "AppShown" }, default: [], keyword: true },
            { name: "actor", type: { optional: "AgentId" }, default: null, keyword: true },
          ],
        },
        platform_alone: { doc: "Not an agent's.", callers: ["platform"], params: [] },
      },
      types: TYPES,
    });
    assert.deepEqual(toolsOf(defined), [
      {
        name: "agents_later",
        description: "Something agents may ask later.",
        inputSchema: {
          type: "object",
          properties: {
            how: { type: "string", enum: ["terminal", "headless"], description: "What holds an agent's process." },
            who: { type: "string", description: "an agent's stable Lighthouse channel id" },
            counts: { type: "object", additionalProperties: { type: "integer" }, default: {} },
            app: { type: "array", items: schemaOf("AppShown", TYPES), default: [] },
          },
          required: ["how"],
        },
      },
    ]);
    assert.deepEqual(schemaOf("AppShown", TYPES).required, ["name", "label"]);
    assert.deepEqual(schemaOf({ either: ["string", "null"] }, TYPES), {
      anyOf: [{ type: "string" }, { type: "null" }],
    });
    assert.deepEqual(schemaOf("NoSuchType", TYPES), {});
  });

  it("asks a call as the agent that makes it, whatever `actor` it gives; answers compact JSON, nulls left out", async () => {
    const { p, asked: seen } = parts({ answers: (op) => ({ actors: [{ id: "c1", name: null, done: true }], op }) });
    const g = new AgentTools(p);
    const got = await g.call(ROWS, "tmp-2", "actors_list", { all: true, actor: "c1" }); // (codex's: as it started)
    assert.deepEqual(got, {
      content: [{ type: "text", text: '{"actors":[{"id":"c1","done":true}],"op":"actors_list"}' }],
      isError: false,
    });
    assert.deepEqual(seen, [["actors_list", { all: true, actor: "c2" }]]); // its session's id, not the one it gave
    // the tool by its name now, agents_list, and by its name before, actors_list: the same call, asked the same way
    const now = await g.call(ROWS, "tmp-2", "agents_list", { all: true, actor: "c1" });
    assert.deepEqual(now, got);
    assert.deepEqual(seen, [
      ["actors_list", { all: true, actor: "c2" }],
      ["actors_list", { all: true, actor: "c2" }],
    ]);
    assert.equal(answerText(null), "null");
  });

  it("gives actors_send's answer whole: what a message taken waits for (SentTo's `waits`, 10.36) said to the agent", async () => {
    const waits = "taken, not given yet: it goes to the agent once its turn ends";
    const sent = { sent: true, to: { id: "t1" }, session: { status: "running", terminal: false, waits } };
    const { p } = parts({ answers: () => sent });
    const got = await new AgentTools(p).call(ROWS, "tmp-2", "actors_send", { ref: "t1", text: "hi" });
    assert.equal(got.isError, false);
    assert.deepEqual(JSON.parse(text(got)), sent);
  });

  it("gives the agent layer's refusal as the tool's error, in its words", async () => {
    const words = "zzz: no actor of your group has that id or name (`lighthouse actors` lists them)";
    const refusing = parts({
      answers: () => {
        throw new RpcError("refused", words);
      },
    });
    const got = await new AgentTools(refusing.p).call(ROWS, "c1", "actors_send", { ref: "zzz", text: "hi" });
    assert.deepEqual(got, { content: [{ type: "text", text: words }], isError: true });
    const broken = parts({
      answers: () => {
        throw new TypeError("the gateway's own");
      },
    });
    // (not the agent layer's word: thrown on, mcp.ts says it as the tool's error with its name)
    await assert.rejects(new AgentTools(broken.p).call(ROWS, "c1", "actors_list", {}), TypeError);
  });

  it("waits WAIT_MOST at most in one call, below the harnesses' limit for it, saying to call again for one not done", async () => {
    const answers = (done: boolean) => (_op: string, args: Record<string, unknown>) => ({
      actors: [{ id: "c2", status: done ? "idle" : "running", done, reply: done ? "Done." : null }],
      seconds: args.seconds ?? "default",
    });
    const { p, asked: seen } = parts({ answers: answers(false) });
    const g = new AgentTools(p);
    const plain = await g.call(ROWS, "c1", "actors_wait", { refs: ["c2"] });
    assert.deepEqual(seen.at(-1), ["actors_wait", { refs: ["c2"], actor: "c1" }]); // its default (600): no more
    assert.ok(!text(plain).includes("again"));
    await g.call(ROWS, "c1", "actors_wait", { refs: ["c2"], seconds: 30 });
    assert.equal(seen.at(-1)?.[1].seconds, 30);
    const cut = await g.call(ROWS, "c1", "actors_wait", { refs: ["c2"], seconds: 3600 });
    assert.equal(seen.at(-1)?.[1].seconds, WAIT_MOST);
    assert.equal(
      text(cut),
      '{"actors":[{"id":"c2","status":"running","done":false}],"seconds":600}\n' + waitedMost("actors_wait", WAIT_MOST),
    );
    assert.equal(
      waitedMost("actors_wait", 600),
      "(One call of agents_wait waits 600 s at most. To wait longer for those not done, call agents_wait again.)",
    );
    const asNow = await g.call(ROWS, "c1", "agents_wait", { refs: ["c2"], seconds: 3600 }); // (its name now: the same)
    assert.equal(text(asNow), text(cut));
    const all = parts({ answers: answers(true) });
    const whole = await new AgentTools(all.p).call(ROWS, "c1", "actors_wait", { refs: ["c2"], seconds: 3600 });
    assert.equal(text(whole), '{"actors":[{"id":"c2","status":"idle","done":true,"reply":"Done."}],"seconds":600}');
    // a definition whose default is longer: bounded all the same
    const longer = {
      calls: AGENT_CALLS.calls.map((c) =>
        c.name !== "actors_wait"
          ? c
          : { ...c, params: c.params.map((x) => (x.name === "seconds" ? { ...x, default: 3600 } : x)) },
      ),
      types: AGENT_CALLS.types,
    };
    const later = parts({ agentCalls: longer, answers: answers(true) });
    await new AgentTools(later.p).call(ROWS, "c1", "actors_wait", { refs: ["c2"] });
    assert.equal(later.asked.at(-1)?.[1].seconds, WAIT_MOST);
    // (the harnesses wait 900 s on a call of this server: harness_kit's MCP_TOOL_SECONDS; tests/test_contributions.py)
    assert.ok(WAIT_MOST < 900);
  });

  it("gives every agent the server at launch, no app installed, for these tools; leaves out an app's tool named so", async () => {
    const g = new AgentTools(parts({ apps: [] }).p);
    g.origin = "http://127.0.0.1:4999";
    const kit = await g.launchKit(ROWS[0]);
    assert.deepEqual(
      kit.tools.map((t) => [t.name, t.url]),
      [[APPS_SERVER, "http://127.0.0.1:4999/mcp/c1"]],
    );
    // what a harness given no MCP server is told instead: how the apps are used, even with no app on yet
    assert.ok(kit.tools[0].instead.startsWith(ABOUT) && kit.tools[0].instead.includes("lighthouse apps call"));
    const none = new AgentTools(parts({ apps: [], agentCalls: { calls: [], types: {} } }).p);
    none.origin = g.origin;
    assert.deepEqual(await none.launchKit(ROWS[0]), { tools: [], hooks: [], instructions: "", pollers: [] });
    const tool = (name: string) => ({ name, description: "", input_schema: { type: "object", properties: {} } });
    const {
      p,
      calls,
      asked: seen,
    } = parts({ apps: [app("actors", { access: "group", tools: [tool("list"), tool("other")] })] });
    const names = (await new AgentTools(p).tools("g")).map((t) => t.name);
    assert.equal(names.filter((n) => n === "agents_list").length, 1);
    assert.ok(!names.includes("actors_list")); // (the agent call's name before the rename: taken too)
    assert.ok(names.includes("actors_other"));
    await new AgentTools(p).call(ROWS, "c1", "actors_list", {});
    await new AgentTools(p).call(ROWS, "c1", "agents_list", {});
    assert.deepEqual([calls.length, seen.length], [0, 2]); // the agent layer's, by either name
  });
});

describe("agent_routes.ts: what agents ask of one another, on an agent's MCP server", () => {
  const body = (r: { body: Buffer }) => JSON.parse(r.body.toString());
  function made() {
    const { p } = parts({ rows: ROWS });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const routes = new Map<string, (r: Req) => unknown>();
    gw.register(
      { add: (m, path, handler) => void (posted(m, path, routes) && routes.set(path, handler)) },
      { answer: () => undefined },
      () => undefined,
    );
    return { routes };
  }

  it("cancels an agent call at the agent service once its harness cancels the tool call (an actors_wait ended)", async () => {
    const seen: AbortSignal[] = [];
    const { p, asked: called } = parts({
      rows: ROWS,
      answers: (_op, _args, signal) =>
        new Promise((_ok, no) => {
          seen.push(signal as AbortSignal);
          signal?.addEventListener("abort", () => no(new RpcError("cancelled", "actors_wait: cancelled")));
        }),
    });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const routes = new Map<string, (r: Req) => unknown>();
    gw.register(
      { add: (m, path, handler) => void (posted(m, path, routes) && routes.set(path, handler)) },
      { answer: () => undefined },
      () => undefined,
    );
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    const call = { name: "actors_wait", arguments: { refs: ["c2"] } };
    const waiting = mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 5, method: "tools/call", params: call }, "c1"));
    for (let i = 0; i < 50 && !seen.length; i++) await new Promise((ok) => setImmediate(ok));
    assert.deepEqual(called, [["actors_wait", { refs: ["c2"], actor: "c1" }]]);
    // another actor's cancel of the same id: not this call
    await mcp(req("/mcp/c2", { jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId: 5 } }, "c2"));
    assert.equal(seen[0].aborted, false);
    const cancelled = await mcp(
      req("/mcp/c1", { jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId: 5 } }, "c1"),
    );
    assert.equal(cancelled.status, 202);
    assert.equal(seen[0].aborted, true); // the agent service's call cancelled: its wait ends (utils/rpc's cancel)
    assert.deepEqual(body(await waiting).result, {
      content: [{ type: "text", text: "actors_wait: cancelled" }],
      isError: true,
    });
    assert.equal(gw.calls.size, 0);
  });

  it("lists them and calls one", async () => {
    const { routes } = made();
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    const now = { tool_names: "agents" }; // (a launch since "Agent, not actor": the agent layer's NAMES_QUERY)
    const listed = body(await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1", now))).result
      .tools as Row[];
    assert.ok(listed.some((t) => t.name === "agents_wait") && !listed.some((t) => t.name === "actors_wait"));
    assert.ok(!listed.some((t) => t.name === "actors_reach" || t.name === "agents_reach"));
    // a run launched before: the same tools, by their names then -- those its harness was let call unasked
    const before = body(await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1"))).result
      .tools as Row[];
    assert.deepEqual(
      before.map((t) => t.name),
      listed.map((t) => String(t.name).replace(/^agents_/, "actors_")),
    );
    assert.deepEqual(
      before.map((t) => [t.description, t.inputSchema]),
      listed.map((t) => [t.description, t.inputSchema]),
    );
    // by either name, from either launch: the same call, asked of the agent layer as the same agent
    for (const query of [now, {}])
      for (const name of ["agents_who", "actors_who"]) {
        const call = { name, arguments: { path: "a.txt" } };
        const got = await mcp(
          req("/mcp/c1", { jsonrpc: "2.0", id: 2, method: "tools/call", params: call }, "c1", query),
        );
        assert.deepEqual(body(got).result, {
          content: [{ type: "text", text: '{"asked":"actors_who"}' }],
          isError: false,
        });
      }
  });
  it("takes a run's call by its names before -- actors_send, with_actors -- as the same call by its names now", async () => {
    // (DESIGN.md, "Agent, not actor") a run launched before (no tool_names query) is listed actors_* and may give
    // with_actors; one launched now, agents_* and with_agents: each the agent layer's actors_send with with_actors,
    // asked as the run's own agent -- answered alike, and refused alike. Both spellings given: with_agents is taken.
    const words = "zzz: no agent of your group has that id or name (`lighthouse agents` lists them)";
    const { p, asked } = parts({
      rows: ROWS,
      answers: (_op, a) => {
        if (a.ref === "zzz") throw new RpcError("refused", words);
        return { sent: true, to: a.ref, with: a.with_actors };
      },
    });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const routes = new Map<string, (r: Req) => unknown>();
    gw.register(
      { add: (m, path, handler) => void (posted(m, path, routes) && routes.set(path, handler)) },
      { answer: () => undefined },
      () => undefined,
    );
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    const send = async (query: Record<string, string>, name: string, args: Record<string, unknown>) =>
      body(
        await mcp(
          req(
            "/mcp/c1",
            { jsonrpc: "2.0", id: 3, method: "tools/call", params: { name, arguments: args } },
            "c1",
            query,
          ),
        ),
      ).result;
    const before = await send({}, "actors_send", { ref: "c2", text: "hi", with_actors: ["c3"] });
    const now = await send({ tool_names: "agents" }, "agents_send", { ref: "c2", text: "hi", with_agents: ["c3"] });
    assert.deepEqual(before, now);
    assert.deepEqual(before, {
      content: [{ type: "text", text: '{"sent":true,"to":"c2","with":["c3"]}' }],
      isError: false,
    });
    const both = await send({ tool_names: "agents" }, "agents_send", {
      ref: "c2",
      text: "hi",
      with_agents: ["c3"],
      with_actors: ["c9"],
    });
    assert.deepEqual(both, now); // (with_agents taken)
    assert.deepEqual(
      asked.map(([op, a]) => [op, a.actor, a.with_actors]),
      [
        ["actors_send", "c1", ["c3"]],
        ["actors_send", "c1", ["c3"]],
        ["actors_send", "c1", ["c3"]],
      ],
    );
    const refused = [
      await send({}, "actors_send", { ref: "zzz", text: "hi", with_actors: ["c3"] }),
      await send({ tool_names: "agents" }, "agents_send", { ref: "zzz", text: "hi", with_agents: ["c3"] }),
    ];
    assert.deepEqual(refused, [
      { content: [{ type: "text", text: words }], isError: true },
      { content: [{ type: "text", text: words }], isError: true },
    ]);
  });
});

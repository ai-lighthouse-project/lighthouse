// shared/run_tokens.ts and the routes it guards (DESIGN.md, "Step 32", 32.2b): an agent's MCP server (/mcp/<actor>),
// `lighthouse apps`' and agapps' (/api/apps/agent, /api/apps/agent/call) and its edit guard's (/api/apps/guard) refuse a
// call made as another agent than its run token's, and one with no token for an agent whose run was given one; the
// holder of the right token is answered, and an agent whose run has none (one from before the update) as before.
// The agent service is a fake here, holding the rule as service/callers.py reads it.
import assert from "node:assert/strict";
import http from "node:http";
import { once } from "node:events";
import { describe, it } from "node:test";
import { RpcError } from "../../utils/rpc/client.ts";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import { firstValues, Router } from "../src/connections/http/router.ts";
import { NO_JOBS } from "../src/connections/services/jobs.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { addRoutes } from "../src/files/routes.ts";
import type { Handler, Req } from "../src/interfaces/http.ts";
import { PROVEN_MS, RunTokens, SAID_MS, tokenOf, type RunOf } from "../src/shared/run_tokens.ts";
import { inst, parts, req, ROWS } from "./agent_tools_parts.ts";

/** The agent service's `run_of`, faked: t1 is c1's run's token, t2 c2's; c1's and c2's runs were given one, the
 * lead's (a run from before the update) none. Each ask kept in `asked`. */
function agentService(asked: string[]): (actor: string, token: string | null) => Promise<RunOf> {
  const tokens: Record<string, string> = { t1: "c1", t2: "c2" };
  const tokened = new Set(["c1", "c2"]);
  return async (actor, token) => {
    asked.push(`${actor} ${token ?? "-"}`);
    if (token) {
      if (!tokens[token]) throw new RpcError("refused", "its run token is no agent run's now");
      if (tokens[token] !== actor)
        throw new RpcError("refused", `its run token is another agent's run than ${actor}'s`);
      return { agent: actor, proven: true };
    }
    if (tokened.has(actor))
      throw new RpcError("refused", `${actor}'s run was given a run token, and this call carries none`);
    return { agent: actor, proven: false };
  };
}

const bearer = (r: Req, token: string): Req => ({ ...r, headers: { ...r.headers, authorization: `Bearer ${token}` } });
const body = (r: { body: Buffer }) => JSON.parse(r.body.toString());
type Route = (r: Req) => Promise<{ status: number; body: Buffer }>;

/** `run` called; its HttpError's status, or 200 where it answered. */
async function statusOf(run: () => Promise<{ status: number } | void>): Promise<number> {
  try {
    const got = await run();
    return got ? got.status : 200;
  } catch (err) {
    return (err as { status?: number }).status ?? 500;
  }
}

describe("run_tokens.ts: whose run a call is", () => {
  it("reads a token from a bearer header, else from the url's query", () => {
    assert.equal(tokenOf({ headers: { authorization: "Bearer abc" }, query: {} }), "abc");
    assert.equal(tokenOf({ headers: { authorization: "bearer  abc " }, query: { run_token: "q" } }), "abc");
    assert.equal(tokenOf({ headers: {}, query: { run_token: "q" } }), "q");
    assert.equal(tokenOf({ headers: { authorization: "Basic abc" }, query: {} }), null);
    assert.equal(tokenOf({ headers: {}, query: {} }), null);
  });

  it("refuses 403 in the agent service's words, keeps an answer a while (longer for a token's), a refusal never", async () => {
    const asked: string[] = [];
    let now = 1_000;
    const runs = new RunTokens({ ask: agentService(asked), now: () => now });
    const none = { headers: {}, query: {} };
    const t1 = { headers: { authorization: "Bearer t1" }, query: {} };
    await assert.rejects(runs.check("c1", none), { status: 403, message: /given a run token/ });
    await assert.rejects(runs.check("c1", none), { status: 403 });
    await assert.rejects(runs.check("c2", t1), { status: 403, message: /another agent's run than c2's/ });
    await assert.rejects(runs.check("", t1), { status: 400 });
    await runs.check("c1", t1);
    await runs.check("c1", { headers: {}, query: { run_token: "t1" } }); // (the same token: kept)
    await runs.check("lead", none);
    await runs.check("lead", none);
    assert.deepEqual(asked, ["c1 -", "c1 -", "c2 t1", "c1 t1", "lead -"]);
    now += SAID_MS + 1;
    await runs.check("lead", none); // taken as said: asked again soon
    await runs.check("c1", t1);
    assert.deepEqual(asked.slice(5), ["lead -"]);
    now += PROVEN_MS;
    await runs.check("c1", t1);
    assert.deepEqual(asked.slice(6), ["c1 t1"]);
  });
});

describe("run_tokens.ts: a run that ended, its token retired (exec identity)", () => {
  it("rechecks both bearer and legacy callers on the same platform after local retirement", async () => {
    let retired = false;
    const runs = new RunTokens({
      now: () => 1_000,
      reuse: () => false,
      ask: async (actor, token) => {
        if (retired) throw new RpcError("refused", "The run has ended.");
        return { agent: actor, proven: token !== null };
      },
    });
    const bearer = { headers: { authorization: "Bearer t1" }, query: {} };
    const legacy = { headers: {}, query: {} };
    await runs.check("c1", bearer);
    await runs.check("lead", legacy);
    retired = true;
    await assert.rejects(runs.check("c1", bearer), { status: 403 });
    await assert.rejects(runs.check("lead", legacy), { status: 403 });
  });

  it("asks again, and refuses at once, a token kept from before its run's end, or once told the agent closed", async () => {
    const asked: string[] = [];
    const retired = new Set<string>();
    const service = agentService(asked);
    let now = 10_000;
    const runs = new RunTokens({
      ask: async (actor, token) => {
        if (token && retired.has(token)) {
          asked.push(`${actor} ${token}`);
          throw new RpcError("refused", "this command's run token belongs to no agent's current run");
        }
        return service(actor, token);
      },
      now: () => now,
    });
    const t1 = { headers: { authorization: "Bearer t1" }, query: {} };
    const t2 = { headers: { authorization: "Bearer t2" }, query: {} };
    await runs.check("c1", t1, null);
    await runs.check("c1", t1, 9_000); // (its run ended before the check: kept)
    assert.deepEqual(asked, ["c1 t1"]);
    now += 1_000;
    retired.add("t1"); // its run ends now: its row says so
    await assert.rejects(runs.check("c1", t1, now), { status: 403, message: /no agent's current run/ });
    assert.deepEqual(asked, ["c1 t1", "c1 t1"]); // (asked again at once, not after PROVEN_MS)
    await runs.check("c2", t2);
    runs.forget("c2"); // told c2 closed (the agent layer's agent_closed)
    retired.add("t2");
    await assert.rejects(runs.check("c2", t2), { status: 403 });
  });
});

describe("the routes made as an agent: its run's token", () => {
  function made(runs = new RunTokens({ ask: agentService([]) }), router?: Router) {
    const { p } = parts({ rows: ROWS, usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] } });
    const gw = new AgentRoutes({ tools: new AgentTools(p), sessions: () => p.sessions(), now: () => 77, runs });
    const routes = new Map<string, Route>();
    const add = (m: string | readonly string[], path: string, handler: (r: Req) => unknown) => {
      if (m === "POST" || (Array.isArray(m) && m.includes("POST"))) routes.set(path, handler as Route);
      router?.add(m, path, handler as Handler);
    };
    gw.register({ add }, { answer: () => undefined }, () => undefined);
    addRoutes(
      { add },
      {
        guard: async () => "an app has it open",
        request: async () => ({ status: 200, body: Buffer.alloc(0) }),
        jobs: NO_JOBS,
        runs,
      },
    );
    return (path: string) => routes.get(path)!;
  }

  it("an agent's MCP server: another run's token or none refused (JSON-RPC -32002, 403), its own answered", async () => {
    const mcp = made()("/mcp/{actor}");
    const list = req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1");
    const none = await mcp(list);
    assert.equal(none.status, 403);
    assert.equal(body(none).error.code, -32002);
    assert.match(body(none).error.message, /given a run token/);
    assert.equal((await mcp(bearer(list, "t2"))).status, 403);
    assert.equal((await mcp(bearer(list, "nobody's"))).status, 403);
    const own = await mcp(bearer(list, "t1"));
    assert.ok(body(own).result.tools.some((t: { name: string }) => t.name === "book_add"));
    const query = await mcp({ ...list, query: { run_token: "t1" } }); // (a harness whose MCP config takes no header)
    assert.ok(body(query).result.tools.length);
    const old = await mcp(req("/mcp/lead", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "lead"));
    assert.ok(body(old).result.tools.length, "a run given no token: answered as before");
  });

  it("`lighthouse apps` and agapps: another run's token or none refused 403, its own answered", async () => {
    const route = made();
    const agent = route("/api/apps/agent");
    const call = route("/api/apps/agent/call");
    const asked = req("/api/apps/agent", { actor: "c1" });
    assert.equal(await statusOf(() => agent(asked)), 403);
    assert.equal(await statusOf(() => agent(bearer(asked, "t2"))), 403);
    assert.equal(body(await agent(bearer(asked, "t1"))).gatherer, "g");
    const called = req("/api/apps/agent/call", { actor: "c1", tool: "book_add", args: {} });
    assert.equal(await statusOf(() => call(called)), 403);
    assert.equal(await statusOf(() => call(bearer(called, "t2"))), 403);
    assert.deepEqual(body(await call(bearer(called, "t1"))).content, [{ type: "text", text: "book_add on b1" }]);
    assert.equal(body(await agent(req("/api/apps/agent", { actor: "lead" }))).gatherer, "g");
  });

  it("rechecks MCP and Files bearer and legacy requests on the same connection after close", async () => {
    let closed = false;
    const router = new Router();
    made(
      new RunTokens({
        now: () => 1_000,
        reuse: () => false,
        ask: async (actor, token) => {
          if (closed) throw new RpcError("refused", "The run has ended.");
          return { agent: actor, proven: token !== null };
        },
      }),
      router,
    );
    const connections = new Set<number>();
    const server = http.createServer(async (incoming, out) => {
      const chunks: Buffer[] = [];
      for await (const chunk of incoming) chunks.push(Buffer.from(chunk));
      connections.add(incoming.socket.remotePort!);
      const url = new URL(incoming.url!, "http://localhost");
      const asked = req(url.pathname, {});
      const status = await statusOf(() =>
        router.handle({
          ...asked,
          body: Buffer.concat(chunks),
          query: firstValues(url.search.slice(1)),
          headers: { authorization: incoming.headers.authorization ?? "" },
        }),
      );
      out.writeHead(status);
      out.end();
    });
    const client = new http.Agent({ keepAlive: true, maxSockets: 1 });
    try {
      server.listen(0, "127.0.0.1");
      await once(server, "listening");
      const address = server.address();
      assert.ok(address && typeof address !== "string");
      const ask = (path: string, data: object, token?: string) =>
        new Promise<number | undefined>((resolve, reject) => {
          const request = http.request(
            {
              hostname: "127.0.0.1",
              port: address.port,
              method: "POST",
              path,
              agent: client,
              headers: token ? { authorization: "Bearer " + token } : {},
            },
            (response) => {
              response.resume();
              response.once("end", () => resolve(response.statusCode));
            },
          );
          request.once("error", reject);
          request.end(JSON.stringify(data));
        });
      const list = { jsonrpc: "2.0", id: 1, method: "tools/list" };
      const guard = { path: "/w/a.tex" };
      const checks = [
        () => ask("/mcp/c1", list, "t1"),
        () => ask("/mcp/lead", list),
        () => ask("/api/apps/guard?gatherer=g&channel=c1", guard, "t1"),
        () => ask("/api/apps/guard?gatherer=g&channel=lead", guard),
      ];
      for (const check of checks) assert.equal(await check(), 200);
      closed = true;
      for (const check of checks) assert.equal(await check(), 403);
      assert.equal(connections.size, 1);
    } finally {
      client.destroy();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });

  it("the edit guard: another run's token or none refused 403, its own answered", async () => {
    const guard = made()("/api/apps/guard");
    const asked = { ...req("/api/apps/guard", { path: "/w/a.tex" }), query: { gatherer: "g", channel: "c1" } };
    assert.equal(await statusOf(() => guard(asked)), 403);
    assert.equal(await statusOf(() => guard(bearer(asked, "t2"))), 403);
    assert.deepEqual(body(await guard(bearer(asked, "t1"))), { deny: "an app has it open" });
    const old = { ...asked, query: { gatherer: "g", channel: "lead" } };
    assert.deepEqual(body(await guard(old)), { deny: "an app has it open" });
  });
});

// connections/mcp/mcp.ts (step 15.8's tool gateway), what the conformance suite does not reach: MCP's answers no harness asks -- and,
// step 23, a tool no list shows called all the same (an executor's: its translations call it).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { Calls, handle, Listings, result } from "../src/connections/mcp/mcp.ts";

const json = (v: unknown) => Buffer.from(JSON.stringify(v));

describe("mcp.ts: the protocol's answers", () => {
  const listings = new Listings(() => 1000);
  const served = {
    tools: [{ name: "t", description: "a tool", inputSchema: { type: "object" as const, properties: {} } }],
    call: (name: string, args: Record<string, unknown>) => {
      if (args.fail) throw new TypeError("it broke");
      return result(`${name} ${JSON.stringify(args)}`);
    },
    at: "apps/x",
    instructions: "use t",
  };

  it("answers initialize with the version asked, or its own; ping; a notification nothing", async () => {
    const [status, first] = await handle(
      json({ jsonrpc: "2.0", id: 1, method: "initialize", params: {} }),
      served,
      listings,
    );
    assert.equal(status, 200);
    let got = first;
    assert.deepEqual(got, {
      jsonrpc: "2.0",
      id: 1,
      result: {
        protocolVersion: "2025-06-18",
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "ag-platform", version: "1" },
        instructions: "use t",
      },
    });
    [, got] = await handle(
      json({ jsonrpc: "2.0", id: "a", method: "initialize", params: { protocolVersion: "2025-03-26" } }),
      { ...served, instructions: "" },
      listings,
    );
    assert.equal((got as unknown as { result: { protocolVersion: string } }).result.protocolVersion, "2025-03-26");
    assert.ok(!("instructions" in (got as { result: object }).result));
    assert.deepEqual(await handle(json({ jsonrpc: "2.0", method: "notifications/initialized" }), served, listings), [
      202,
      null,
    ]);
    assert.deepEqual(await handle(json({ jsonrpc: "2.0", id: null, method: "ping" }), served, listings), [
      200,
      { jsonrpc: "2.0", id: null, result: {} },
    ]);
  });

  it("refuses what is not JSON-RPC 2.0, a method no one answers, a body not JSON", async () => {
    assert.deepEqual(await handle(Buffer.from("{nope"), served, listings), [
      400,
      { jsonrpc: "2.0", id: null, error: { code: -32700, message: "not JSON" } },
    ]);
    assert.deepEqual(await handle(Buffer.alloc(0), served, listings), [
      200,
      { jsonrpc: "2.0", id: null, error: { code: -32600, message: "not a JSON-RPC 2.0 message" } },
    ]);
    const [, got] = await handle(json({ jsonrpc: "2.0", id: 2, method: "resources/list" }), served, listings);
    assert.deepEqual(got, { jsonrpc: "2.0", id: 2, error: { code: -32601, message: 'no method "resources/list"' } });
    const [, none] = await handle(json({ jsonrpc: "2.0", id: 3 }), served, listings);
    assert.equal((none as { error: { message: string } }).error.message, "no method null");
  });

  it("answers a batch with its answers, notifications alone with nothing", async () => {
    const [status, got] = await handle(
      json([1, { jsonrpc: "2.0", method: "notifications/x" }, { jsonrpc: "2.0", id: 9, method: "ping" }]),
      served,
      listings,
    );
    assert.equal(status, 200);
    assert.deepEqual(got, [
      { jsonrpc: "2.0", id: null, error: { code: -32600, message: "not a JSON-RPC 2.0 message" } },
      { jsonrpc: "2.0", id: 9, result: {} },
    ]);
    assert.deepEqual(await handle(json([]), served, listings), [202, null]);
  });

  it("keeps when an endpoint listed its tools, and tells it", async () => {
    const told: [string, number][] = [];
    const kept = new Listings(() => 1234.5);
    kept.onListed = (at, when) => told.push([at, when]);
    assert.equal(kept.listed("apps/x"), null);
    await handle(json({ jsonrpc: "2.0", id: 1, method: "ping" }), served, kept);
    assert.equal(kept.listed("apps/x"), null); // only a list of its tools counts
    await handle(json([{ jsonrpc: "2.0", id: 1, method: "tools/list" }]), served, kept); // in a batch too
    assert.equal(kept.listed("apps/x"), 1234.5);
    assert.deepEqual(told, [["apps/x", 1234.5]]);
    await handle(json({ jsonrpc: "2.0", id: 1, method: "tools/list" }), { ...served, at: null }, kept);
    assert.equal(told.length, 1); // no endpoint: kept nowhere
  });

  it("calls a tool listed; refuses another, as a result where it says how, else the protocol's error", async () => {
    let [, got] = await handle(
      json({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "t", arguments: { a: 1 } } }),
      served,
      listings,
    );
    assert.deepEqual(got, { jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: 't {"a":1}' }] } });
    [, got] = await handle(
      json({ jsonrpc: "2.0", id: 2, method: "tools/call", params: { name: "t", arguments: { fail: true } } }),
      served,
      listings,
    );
    assert.deepEqual((got as { result: unknown }).result, {
      content: [{ type: "text", text: "TypeError: it broke" }],
      isError: true,
    });
    [, got] = await handle(
      json({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "u" } }),
      served,
      listings,
    );
    assert.deepEqual((got as { error: unknown }).error, { code: -32602, message: 'no tool "u"' });
    [, got] = await handle(
      json({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: null } }),
      { ...served, unknown: (n) => `${n}: gone` },
      listings,
    );
    assert.deepEqual((got as { result: unknown }).result, {
      content: [{ type: "text", text: "null: gone" }],
      isError: true,
    });
    [, got] = await handle(
      json({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "t", arguments: [1] } }),
      served,
      listings,
    );
    assert.deepEqual((got as { error: unknown }).error, { code: -32602, message: "arguments: an object, please" });
  });

  it("aborts a call its client cancels by its id, or hangs up on; another endpoint's or id's cancel touches none", async () => {
    const calls = new Calls();
    const signals: AbortSignal[] = [];
    const waiting = {
      ...served,
      call: (_name: string, _args: Record<string, unknown>, signal?: AbortSignal) =>
        new Promise<ReturnType<typeof result>>((_ok, no) => {
          signals.push(signal as AbortSignal);
          signal?.addEventListener("abort", () => no(new Error(`stopped: ${String(signal.reason)}`)));
        }),
    };
    const asked = handle(
      json({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name: "t" } }),
      waiting,
      listings,
      calls,
    );
    await new Promise((ok) => setImmediate(ok));
    assert.equal(calls.size, 1);
    const cancel = (requestId: unknown, at = served.at) =>
      handle(
        json({ jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId, reason: "Esc" } }),
        { ...waiting, at },
        listings,
        calls,
      );
    assert.deepEqual(await cancel(8), [202, null]); // another id
    assert.deepEqual(await cancel(7, "apps/y"), [202, null]); // another endpoint's
    assert.equal(signals[0].aborted, false);
    assert.deepEqual(await cancel(7), [202, null]);
    assert.equal(signals[0].aborted, true);
    assert.deepEqual(await asked, [200, { jsonrpc: "2.0", id: 7, result: result("Error: stopped: Esc", true) }]);
    assert.equal(calls.size, 0); // forgotten once answered
    const hangUp = new AbortController();
    const gone = handle(
      json({ jsonrpc: "2.0", id: 9, method: "tools/call", params: { name: "t" } }),
      { ...waiting, gone: hangUp.signal },
      listings,
      calls,
    );
    await new Promise((ok) => setImmediate(ok));
    hangUp.abort("hung up");
    assert.equal((await gone)[0], 200);
    assert.equal(signals[1].aborted, true);
    assert.equal(calls.size, 0);
  });

  it("throws, as Python's AttributeError, for params not an object where they are read", async () => {
    await assert.rejects(
      handle(json({ jsonrpc: "2.0", id: 1, method: "initialize", params: [1] }), served, listings),
      (err: Error) => err.name === "AttributeError" && err.message === "'list' object has no attribute 'get'",
    );
    const [, got] = await handle(json({ jsonrpc: "2.0", id: 1, method: "ping", params: "x" }), served, listings);
    assert.deepEqual(got, { jsonrpc: "2.0", id: 1, result: {} });
  });
});

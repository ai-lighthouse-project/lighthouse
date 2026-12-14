// The protocol's core, run in Node: nothing of a browser's is needed for any of it.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  apiPath,
  bindArgs,
  CALLS,
  camel,
  compatible,
  definitionName,
  failed,
  failure,
  FrameReader,
  frameBytes,
  HANDLERS,
  handlerArgs,
  handlerKey,
  makeStream,
  MARK,
  pack,
  PAGE_WAIT,
  PageCalls,
  Peer,
  PROTOCOL,
  SYSTEM,
  toolResult,
  unpack,
  type Message,
  type ToPage,
} from "./index.ts";

const tick = () => new Promise((r) => setTimeout(r, 0));

describe("the definition", () => {
  it("has each call a panel makes, each handler it registers, and the system tier's calls apart", () => {
    assert.match(PROTOCOL, /^\d+\.\d+$/);
    assert.deepEqual(CALLS["agents.send"].params, ["channel", "text", "kind?", "fields?"]); // (1.11: kind, fields)
    assert.equal(CALLS["events.subscribe"].stream, true);
    assert.equal(CALLS["ui.native_place"].where, "panel");
    assert.equal(CALLS["panels.tell"], undefined); // the backend's own: not a panel's
    assert.deepEqual(HANDLERS.panel_tool, {
      as: "tools.handle",
      key: "tool",
      params: ["tool", "args", "caller"],
      answers: true,
    });
    assert.ok(SYSTEM["agents.view"].stream);
    for (const c of [...Object.values(CALLS), ...Object.values(SYSTEM)]) assert.ok(["both", "panel"].includes(c.where));
  });

  it("names its calls as JavaScript does, and back", () => {
    assert.equal(camel("native_place"), "nativePlace");
    assert.equal(definitionName("ui.nativePlace"), "ui.native_place");
    assert.equal(definitionName("ui.native_place"), "ui.native_place");
    assert.ok(compatible("1.3", "1.0"));
    assert.ok(!compatible("2.0", PROTOCOL));
  });
});

describe("a call's arguments", () => {
  const params = ["types", "after?", "channel?"];
  it("by name: the required in order, the optional in one object after them", () => {
    assert.deepEqual(bindArgs("e.read", params, [["a"]]), { types: ["a"] });
    assert.deepEqual(bindArgs("e.read", params, [["a"], { after: 4, channel: undefined }]), { types: ["a"], after: 4 });
  });
  it("the agent as `agent`, or `channel` as it was named before: the wire's `channel` either way", () => {
    // (DESIGN.md, "Agent, not actor"; SDK_NAMES, pickAgent)
    const read = (o: object) => bindArgs("e.read", params, [["a"], o]);
    assert.deepEqual(read({ agent: "c1" }), { types: ["a"], channel: "c1" });
    assert.deepEqual(read({ channel: "c1" }), { types: ["a"], channel: "c1" });
    assert.deepEqual(read({ agent: "c1", channel: "c1" }), { types: ["a"], channel: "c1" });
    assert.deepEqual(read({ channel: "c1", agent: "c1", after: 2 }), { types: ["a"], channel: "c1", after: 2 });
    assert.deepEqual(read({ agent: null, channel: "c1" }), { types: ["a"], channel: "c1" }); // (null: not given)
    assert.deepEqual(read({ agent: "c1", channel: null }), { types: ["a"], channel: "c1" });
    assert.deepEqual(read({ channel: "" }), { types: ["a"], channel: "" }); // (`channel` alone: as before)
    // two agents, either order; an `agent` that is no agent's id: refused, nothing bound
    for (const o of [
      { agent: "c1", channel: "c2" },
      { channel: "c2", agent: "c1" },
      { agent: "c1", channel: "" },
    ])
      assert.throws(() => read(o), /e\.read: agent and channel name different agents/);
    for (const agent of ["", 5, {}, ["c1"]])
      assert.throws(() => read({ agent }), /e\.read: agent: an agent's id \(a non-empty string\)/);
    assert.throws(() => read({ agent: "", channel: "" }), /agent: an agent's id/);
  });
  it("takes an option by its own name alone: none inherited", () => {
    for (const k of ["toString", "constructor", "hasOwnProperty", "valueOf"])
      assert.throws(
        () => bindArgs("e.read", params, [["a"], { [k]: 1 }]),
        new RegExp(`no option ${k} \\(after, agent\\)`),
      );
  });
  it("refused, saying why, when they are not so", () => {
    assert.throws(() => bindArgs("e.read", params, []), /e\.read: types required/);
    assert.throws(() => bindArgs("e.read", params, [["a"], {}, 3]), /3 arguments, it takes 1 and its options/);
    assert.throws(() => bindArgs("e.read", params, [["a"], [1]]), /its options as an object \{after, agent\}/);
    assert.throws(() => bindArgs("e.read", params, [["a"], { limit: 1 }]), /no option limit \(after, agent\)/);
    assert.throws(() => bindArgs("a.attached", [], [{}]), /1 arguments, it takes 0$/);
  });
  it("a handler's: what it is for, and the rest in order", () => {
    const tool = HANDLERS.panel_tool;
    const args = { tool: "add", args: { x: 1 }, caller: { panel: "k1" } };
    assert.equal(handlerKey(tool, args), "add");
    assert.deepEqual(handlerArgs(tool, args), [{ x: 1 }, { panel: "k1" }]);
    assert.equal(handlerKey(HANDLERS.link, { form: "f" }), "");
  });
  it("a tool's result as the protocol carries it", () => {
    assert.deepEqual(toolResult("hi"), { content: [{ type: "text", text: "hi" }] });
    const r = { content: [{ type: "text", text: "x" }], isError: true };
    assert.equal(toolResult(r), r);
    assert.deepEqual(toolResult({ n: 1 }), { content: [{ type: "text", text: '{"n":1}' }] });
  });
  it("a backend's route for an instance", () => {
    assert.equal(apiPath("/api/notes?x=1", { y: 2, z: null }, "g", "i1"), "/api/notes?x=1&y=2&gatherer=g&instance=i1");
    assert.equal(apiPath("a/b", undefined, "g h", "i"), "/api/a/b?gatherer=g+h&instance=i");
  });
});

describe("errors by kind", () => {
  it("a failure has its kind", () => {
    assert.equal(failure("busy", "its terminal is busy").kind, "busy");
    assert.equal(failure(null).kind, "error");
    assert.equal(failure("gone").message, "gone");
  });
  it("an HTTP answer's: the backend's kind and words, else its status's", () => {
    assert.deepEqual({ ...failed(409, { error: "busy", message: "later" }) }, { kind: "busy", status: 409 });
    assert.equal(failed(409, { error: "busy", message: "later" }).message, "later");
    const old = failed(404, { error: "no such page" });
    assert.equal(old.kind, "not_found");
    assert.equal(old.message, "no such page");
    assert.equal(failed(500, null, "boom").kind, "error");
    assert.equal(failed(504, null, "").message, "504");
  });
});

describe("bytes in a message", () => {
  it("go in one blob after it, each a reference in its JSON, and come back in place", () => {
    const a = new Uint8Array([1, 2, 3]),
      b = new Uint8Array([9]);
    const [value, blob] = pack({ call: "docs.edit", args: { update: a, more: [b, "x"] } });
    assert.deepEqual(value, {
      call: "docs.edit",
      args: { update: { $bytes: [0, 3] }, more: [{ $bytes: [3, 1] }, "x"] },
      bytes: 4,
    });
    assert.deepEqual([...blob!], [1, 2, 3, 9]);
    const back = unpack<{ args: { update: Uint8Array; more: [Uint8Array, string] } }>(value, blob!);
    assert.deepEqual([...back.args.update], [1, 2, 3]);
    assert.deepEqual([...back.args.more[0]], [9]);
  });
  it("none: no blob", () => {
    assert.deepEqual(pack({ id: 1, call: "x", args: {} }), [{ id: 1, call: "x", args: {} }, null]);
  });
});

describe("frames", () => {
  it("are read however the bytes are cut, each head and its data (or none)", () => {
    const bytes = new Uint8Array([
      ...frameBytes({ kind: "a" }, new Uint8Array([5, 6])),
      ...frameBytes({ kind: "b" }),
      ...frameBytes({ kind: "c" }, new Uint8Array(0)),
    ]);
    for (const cut of [1, 3, 8, 11, bytes.length]) {
      const r = new FrameReader();
      const got = [];
      for (let at = 0; at < bytes.length; at += cut) got.push(...r.push(bytes.subarray(at, at + cut)));
      assert.ok(r.whole);
      assert.deepEqual(
        got.map((f) => [f.head.kind, f.data && [...f.data]]),
        [
          ["a", [5, 6]],
          ["b", null],
          ["c", []],
        ],
      );
    }
  });
  it("cut off inside one: not whole", () => {
    const r = new FrameReader();
    assert.deepEqual(r.push(frameBytes({ kind: "a" }).subarray(0, 9)), []);
    assert.ok(!r.whole);
  });
});

describe("a stream", () => {
  it("gives its items to each listener and each for-await, until its end", async () => {
    let give: (v: number) => void = () => {},
      end: (e: Error | null) => boolean = () => false;
    let stopped = 0;
    const s = makeStream<number>((item, e) => {
      give = item;
      end = e;
      return () => stopped++;
    });
    const seen: number[] = [];
    s.on((v) => seen.push(v));
    const it = s[Symbol.asyncIterator]();
    give(1);
    assert.deepEqual(await it.next(), { value: 1, done: false });
    const next = it.next();
    give(2);
    assert.deepEqual(await next, { value: 2, done: false });
    end(null);
    give(3); // after its end: none
    assert.deepEqual(await it.next(), { value: undefined, done: true });
    assert.deepEqual(seen, [1, 2]);
    assert.equal(await s.done, null);
    s.close();
    assert.equal(stopped, 0); // ended by the other side: nothing to stop
  });
  it("closed from this side: stopped; failed: its iterator throws", async () => {
    let stopped = 0;
    const s = makeStream<number>(() => () => stopped++);
    s.close();
    s.close();
    assert.equal(stopped, 1);
    const f = makeStream<number>((_i, end) => void queueMicrotask(() => end(failure("refused", "no"))));
    await assert.rejects(f[Symbol.asyncIterator]().next(), /no/);
    assert.equal(((await f.done) as Error & { kind: string }).kind, "refused");
  });
});

describe("a connection's peer", () => {
  function pair(serve?: (call: string, args: Record<string, unknown>) => Promise<unknown>) {
    const sent: Message[] = [];
    let open = true;
    const peer = new Peer({
      send: (m) => sent.push(m),
      open: () => open,
      first: 1,
      what: "the panel's connection",
      serve,
    });
    return { peer, sent, close: () => (open = false) };
  }

  it("asks with its own ids (a panel's odd) and takes each reply, or its failure by kind", async () => {
    const { peer, sent } = pair();
    const a = peer.ask("agents.list", { all: true }),
      b = peer.ask("agents.send", { channel: "c", text: "hi" });
    assert.deepEqual([a.id, b.id], [1, 3]);
    assert.deepEqual(sent[0], { id: 1, call: "agents.list", args: { all: true } });
    peer.take({ reply: 3, error: "refused", message: "may not message the actors" });
    peer.take({ reply: 1, value: [{ channel: "c" }] });
    assert.deepEqual(await a.promise, [{ channel: "c" }]);
    await assert.rejects(b.promise, (e: Error & { kind: string }) => e.kind === "refused" && /may not/.test(e.message));
    peer.take({ reply: 1, value: "again" }); // answered once: no more
  });

  it("streams a call's items until its end, and cancels one closed from its side", async () => {
    const { peer, sent } = pair();
    const s = peer.stream<{ row_id: number }>("events.subscribe", { types: ["x"] });
    const got: number[] = [];
    s.on((e) => got.push(e.row_id));
    peer.take({ reply: 1, stream: true });
    peer.take({ stream: 1, item: { row_id: 4 } });
    peer.take({ stream: 1, item: { row_id: 5 } });
    s.close();
    assert.deepEqual(sent.at(-1), { cancel: 1 });
    peer.take({ stream: 1, item: { row_id: 6 } });
    assert.deepEqual(got, [4, 5]);
    const t = peer.stream("agents.states");
    peer.take({ reply: 3, stream: true });
    peer.take({ stream: 3, error: "gone", message: "the platform stopped" });
    assert.equal(((await t.done) as Error & { kind: string }).kind, "gone");
  });

  it("serves the other side's calls, answering each with its value or its failure", async () => {
    const { peer, sent } = pair(async (call, args) => {
      if (call === "intent") return undefined;
      throw failure("not_found", `${String(args.tool)}: no such tool`);
    });
    peer.take({ id: 2, call: "intent", args: { kind: "open-file" } });
    peer.take({ id: 4, call: "panel_tool", args: { tool: "nope" } });
    await tick();
    assert.deepEqual(sent, [
      { reply: 2, value: null },
      { reply: 4, error: "not_found", message: "nope: no such tool" },
    ]);
  });

  it("fails what waits as the connection goes, and what is asked while it is closed", async () => {
    const { peer, close } = pair();
    const a = peer.ask("agents.list");
    const s = peer.stream("events.subscribe", { types: [] });
    peer.take({ reply: 3, stream: true });
    peer.gone("the panel's connection to the platform closed");
    await assert.rejects(a.promise, (e: Error & { kind: string }) => e.kind === "gone");
    assert.equal(((await s.done) as Error & { kind: string }).kind, "gone");
    close();
    await assert.rejects(peer.ask("events.read").promise, /events\.read: the panel's connection is closed/);
    const refused = peer.ask("agents.list", {}, null, () => failure("refused", "a popup has none"));
    await assert.rejects(refused.promise, /a popup has none/);
  });
});

describe("a panel's calls of the page's", () => {
  it("are answered by their ids, a port handed with one put in it, and fail after the page's wait", async () => {
    const posted: ToPage[] = [];
    const page = new PageCalls((m) => posted.push(m));
    const a = page.call("_hello", { protocol: PROTOCOL });
    const b = page.call("ui.popup", { name: "pick" });
    const c = page.call("ui.focus", { channel: "c" });
    assert.deepEqual(posted[0], { ag: MARK, id: 1, op: "_hello", args: { protocol: PROTOCOL } });
    assert.ok(page.answered({ ag: MARK, re: 1, ok: true, value: { instance: {} } }));
    assert.ok(page.answered({ ag: MARK, re: 2, ok: true, value: { id: "p1" } }, "PORT"));
    assert.ok(page.answered({ ag: MARK, re: 3, ok: false, error: "not an actor" }));
    assert.ok(!page.answered({ ag: MARK, re: 3, ok: true }));
    assert.deepEqual(await a, { instance: {} });
    assert.deepEqual(await b, { id: "p1", port: "PORT" });
    await assert.rejects(c, /not an actor/);
    assert.equal(PAGE_WAIT, 30000);
  });

  it("stream: items by their id until the page ends it, closed by the panel with _close, a refusal by its kind", async () => {
    const posted: ToPage[] = [];
    const page = new PageCalls((m) => posted.push(m));
    const s = page.stream("layout.watch", {});
    assert.deepEqual(posted[0], { ag: MARK, id: 1, op: "layout.watch", args: {}, stream: true });
    const got: unknown[] = [];
    s.on((v) => got.push(v));
    assert.ok(page.answered({ ag: MARK, re: 1, item: { tabs: [] } }));
    assert.ok(page.answered({ ag: MARK, re: 1, item: { tabs: [1] } }));
    assert.deepEqual(got, [{ tabs: [] }, { tabs: [1] }]);
    s.close();
    assert.deepEqual(posted[1], { ag: MARK, op: "_close", args: { id: 1 } });
    assert.ok(!page.answered({ ag: MARK, re: 1, item: {} })); // (closed: no longer its)
    const refused = page.stream("notify.system", { title: "t" });
    assert.ok(page.answered({ ag: MARK, re: 2, end: true, error: "no leave", kind: "refused" }));
    const e = (await refused.done) as Error & { kind?: string };
    assert.equal(e.kind, "refused");
    refused.close();
    assert.deepEqual(posted.slice(2), [{ ag: MARK, id: 2, op: "notify.system", args: { title: "t" }, stream: true }]);
    const no = page.call("layout.show", { group: "g", item: "c" });
    page.answered({ ag: MARK, re: 3, ok: false, error: "may not", kind: "refused" });
    await assert.rejects(no, (x: Error & { kind?: string }) => x.kind === "refused");
  });
});

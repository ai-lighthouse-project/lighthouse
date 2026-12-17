// What the reader touched (step 26: relationships/marks/touched.ts), in relationships/ whole (relationships_home.ts's
// fixture): a folder renamed or moved, actors moved and the folder they went in, an actor saved -- through the page's
// own calls (tree.*) and route (/api/saved) -- and nothing an agent's own `lighthouse actors` does; and
// what agents/' pane marks (its `touched` part): Chat's message, answer and rename, not a terminal opened.
import assert from "node:assert/strict";
import os from "node:os";
import { describe, it } from "node:test";
import { mk } from "./list_view.ts";
import { Calls } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import { type Row, withAgents as home } from "./relationships_home.ts";

/** agents/' parts over an agent service answering `calls` (none: refused, NotFound), its other parts idle. */
function parts(calls: Record<string, (a: Row) => unknown>): AgentsParts {
  return {
    saved: () => ({}),
    agents: {
      call: async (op, args = {}) => {
        const fn = calls[op];
        if (!fn) throw Object.assign(new Error(`no ${op} here`), { name: "RpcError", kind: "not_found", details: {} });
        return fn(args);
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    home: {
      read: async () => ({}),
      watch: () => ({ wait: async () => false, take: () => [false, false, new Set<number>()], wake: () => undefined }),
      drop: () => undefined,
      timing: { keepalive: 15, coalesce: 0 },
    },
    coordinator: async () => ({ session_id: "coord" }),
    attached: () => [],
    instance: (b) => ({ title: "", data: {}, name: "", folder: null, ...b }),
    apps: {
      sendAgent: async () => undefined,
      startAgent: async () => "new",
      messenger: { send: async () => undefined },
    },
    uploads: os.tmpdir(),
    now: () => 1000,
    say: () => undefined,
  };
}

/** A call's context: an app's, first party and asking `chat` by default (Chat's). */
function ctx(caps: Row = { chat: true }, firstParty = true, name = "chat"): CallContext {
  return {
    who: { name, manifest: { name, label: name, capabilities: caps }, firstParty, instanced: true, serves: null },
    instance: null,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  } as CallContext;
}

describe("what the reader touched (step 26)", () => {
  it("marks a folder renamed or moved, agents moved and the folder they went in, an agent saved", async () => {
    const p = home([
      { session_id: "a1", gatherer: "g", cwd: "" },
      { session_id: "a2", gatherer: "g", cwd: "" },
    ]);
    const f = mk(p, "F");
    const k = mk(p, "K");
    const t = p.places.treeCalls;
    assert.deepEqual(p.reader.touched(), new Set(), "nothing yet");
    await t.rename({ node: `folder:${f}`, name: "Renamed" });
    assert.deepEqual(p.reader.touched(), new Set([`folder:${f}`]));
    await t.move({ to: `folder:${k}`, items: ["a1"], group: "g" }); // (dragged in, or started there with "+")
    assert.deepEqual(p.reader.touched(), new Set([`folder:${f}`, "a1", `folder:${k}`]));
    await t.move({ to: `folder:${k}`, nodes: [`folder:${f}`] });
    await t.move({ to: "all", items: ["a2"], group: "g", plan: true });
    assert.ok(!p.reader.touched().has("a2"), "a plan moves nothing");
    p.reader.save({ gatherer: "g", channel: "a2", saved: true });
    assert.ok(p.reader.touched().has("a2"), "saved");
  });

  it("rolls back a new agent's folder placement if recording its folder touch fails", async () => {
    const p = home([{ session_id: "a1", gatherer: "g", cwd: "" }]);
    const to = `folder:${mk(p, "Work")}`;
    p.store.transaction("relationships", ["touched"], (db) =>
      db.exec(
        "CREATE TRIGGER fail_folder BEFORE INSERT ON touched WHEN NEW.item LIKE 'folder:%' BEGIN SELECT RAISE(ABORT, 'folder touch failed'); END",
      ),
    );
    await assert.rejects(p.places.treeCalls.move({ to, items: ["a1"], group: "g" }), /folder touch failed/);
    assert.equal(p.places.filing.read().items.has("a1"), false);
    assert.deepEqual(p.reader.touched(), new Set());
  });

  it("marks nothing for an agent's own `lighthouse actors` moves, nor its saves", async () => {
    const p = home([
      { session_id: "c", gatherer: "g", cwd: "", role: "coordinator" },
      { session_id: "a1", gatherer: "g", cwd: "" },
    ]);
    mk(p, "F");
    await p.places.actors.answer("c", "move", { refs: ["a1"], folder: "F" });
    await p.places.actors.answer("c", "folder", { do: "rename", name: "F", to: "G" });
    assert.deepEqual(p.reader.touched(), new Set());
  });

  it("answers the agent service which of a group's agents were touched (application.touched): not folders", async () => {
    const p = home([
      { session_id: "a1", gatherer: "g", cwd: "" },
      { session_id: "a2", gatherer: "g", cwd: "" },
      { session_id: "b1", gatherer: "h", cwd: "" },
    ]);
    const answered: Record<string, (a: Row) => unknown> = {};
    p.reader.register(
      { answer: () => undefined } as never,
      { add: () => undefined } as never,
      {
        answer: (service: string, calls: Record<string, (a: Row) => unknown>) => {
          if (service === "application") Object.assign(answered, calls);
        },
      } as never,
    );
    const touched = answered.touched as (a: Row) => string[];
    assert.deepEqual(touched({ group: "g" }), [], "none yet");
    const f = mk(p, "F");
    await p.places.treeCalls.move({ to: `folder:${f}`, items: ["a1"], group: "g" }); // moved: it and its folder
    p.reader.save({ gatherer: "h", channel: "b1", saved: true }); // saved, in its group
    p.reader.touch(null, ["a2"]); // Chat's answer, its group not known
    assert.deepEqual(touched({ group: "g" }), ["a1", "a2"]);
    assert.deepEqual(touched({ group: "h" }), ["a2", "b1"]);
    assert.deepEqual(touched({ group: "elsewhere" }), ["a2"]);
  });
});

describe("what the reader touched, as agents/' pane marks it (step 26)", () => {
  it("mark an agent the reader messaged, answered or renamed touched -- not one whose terminal they opened (step 26)", async () => {
    const touched: [string, string | null | undefined][] = [];
    const p = parts({
      session: () => ({ session_id: "a", gatherer: "g", terminal: true }),
      send: () => ({ queued: false }),
      answer: () => 1,
      rename: () => ({ name: "Night watch" }),
      open_terminal: () => "a",
      resize: () => 1,
    });
    p.touched = (channel, group) => void touched.push([channel, group]);
    const pane = new Pane(p);
    const answers = pane.answers();
    const calls = new Calls(p, pane).answers();
    const opened = new AbortController();
    const c = { ...ctx(), signal: opened.signal };
    await answers["agents.terminal"](c, { channel: "a", open: true, cols: 80, rows: 24 });
    await answers["agents.terminal"](c, { channel: "a", cols: 80, rows: 24 });
    opened.abort();
    assert.deepEqual(touched, [], "its Chat or Terminal opened: not touched");
    await calls["agents.answer"](ctx({ agents: true }, false, "notes"), { channel: "a", call: "q", choice: {} });
    assert.deepEqual(touched, [], "an app's answer: not the reader's");
    await calls["agents.send"](ctx(), { channel: "a", text: "hi" });
    await calls["agents.answer"](ctx(), { channel: "a", call: "q", choice: { answer: "yes" } });
    await answers["agents.rename"](ctx(), { channel: "a", name: "Night watch", group: "g" });
    assert.deepEqual(touched, [
      ["a", "g"],
      ["a", null],
      ["a", "g"],
    ]);
  });
});

describe("an agent's terminal, as agents/' pane streams it", () => {
  it("show what it prints when sizing it is refused -- another instance's agent, its instance slow to answer", async () => {
    const p = parts({
      session: () => ({ session_id: "a", gatherer: "g", terminal: true }),
      resize: () => {
        throw Object.assign(new Error("the Lighthouse instance b went before it answered resize"), {
          name: "RpcError",
          kind: "refused",
          details: {},
        });
      },
      output_after: (a) => (a.since === -1 ? [Buffer.from("hello").toString("base64"), 5, true, null] : null),
    });
    const answers = new Pane(p).answers();
    const streamed = (await answers["agents.terminal"](ctx(), { channel: "a", cols: 80, rows: 24 })) as {
      items: AsyncIterable<Row>;
    };
    const got: Row[] = [];
    for await (const item of streamed.items) got.push(item);
    assert.deepEqual(
      got.map((i) => ("data" in i ? Buffer.from(i.data as Buffer).toString() : i)),
      ["hello", { exit: null }],
    );
  });
});

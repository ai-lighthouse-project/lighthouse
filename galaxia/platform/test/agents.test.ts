// agents/ (step 15.6), its own rules -- what the conformance suite reaches only through a real agent layer, or by
// timing: what agents.state says an agent asks and why it fails (the Python server's calls.py's `_asking`,
// `_failing`), an agent's record as agents.now answers it (pane.py's `record_now`), the group a call names (`group_of`), a
// message its box cannot take (busy), the agent layer's refusals by their kind, a pasted file kept, the streams woken
// by the hub (agents.view's order: the agent listed, the harnesses, its detail; agents.now's change), and Python's
// int(), float(), bytes() of an argument.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import { describe, it } from "node:test";
import { Calls } from "../src/agents/calls.ts";
import { answers, executorOpening, openExecutor } from "../src/agents/starts.ts";
import { answers as executorAnswers } from "../src/agents/executors.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { bytesOf, decimal } from "../src/shared/arguments.ts";
import { recordNow } from "../src/agents/pane/views.ts";
import { AppError, type Streamed } from "../src/interfaces/dispatch.ts";

import { ctx, parts, refused, type Row } from "./agents_parts.ts";

describe("an agent's own now", () => {
  it("is its record as the home lists it, in AgentNow's fields", () => {
    const now = recordNow("g", {
      channel: "a1",
      status: "running",
      running: true,
      harness: "claude",
      state: { code: "running", takes_back: true, cut_off: null, as_of: 12 },
      session: { queued: [1, "x"], sent: [{ at: 1 }], unsent: [{ cid: "c" }], ended: 2.5, terminal: true, box: "hi" },
    });
    assert.deepEqual(Object.keys(now), [
      "agent",
      "group",
      "status",
      "code",
      "turn_over",
      "running",
      "stopped",
      "cut_off",
      "cut",
      "stop",
      "failing",
      "asking",
      "background",
      "taken_back",
      "queued",
      "sent",
      "unsent",
      "waiting_for",
      "native_only",
      "ended",
      "terminal",
      "harness",
      "esc_takes_back",
      "queue_ends_with_process",
      "as_of",
      "todos",
      "todos_at",
    ]);
    assert.equal(now.turn_over, true);
    assert.deepEqual([now.queued, now.unsent], [["1", "x"], [{ cid: "c" }]]); // (step 41: `unsent`, what Chat says)
    assert.deepEqual(now.terminal, {
      open: true,
      shown: null,
      box: "hi",
      stopped_at: null,
      typed: null,
      answered: null,
    });
    assert.equal(now.esc_takes_back, true);
    assert.equal(now.as_of, 12); // the events its status came of: through row 12
    const bare = recordNow("g", { channel: "b", status: "background", turn_over: false });
    assert.equal(bare.code, "background");
    assert.equal(bare.turn_over, false);
    assert.equal(bare.harness, null);
    assert.equal(bare.as_of, 0); // (a record of before it said)
    assert.deepEqual([bare.ended, bare.todos, bare.todos_at, bare.unsent], [0, [], null, []]); // (steps 30, 41: the same)
    // when an answer from the page was last typed into its terminal: the home's, else its session's
    const answered = (record: Record<string, unknown>) =>
      (recordNow("g", record).terminal as { answered: unknown }).answered;
    assert.equal(answered({ channel: "a", answer: { call: "x", at: 40.5 }, session: { answer: { at: 30 } } }), 40.5);
    assert.equal(answered({ channel: "a", session: { terminal: true, answer: { call: "x", at: 30 } } }), 30);
    assert.equal(answered({ channel: "a", answer: { call: "x", at: null } }), null);
    assert.deepEqual(
      [now.waiting_for, now.native_only, bare.waiting_for, bare.native_only],
      [null, false, null, false],
    );
    const tools = recordNow("g", {
      channel: "a1",
      session: { waiting_for: "waiting for its tools: X", native_only: true },
    });
    assert.deepEqual([tools.waiting_for, tools.native_only], ["waiting for its tools: X", true]); // (what Chat says)
    const listed = recordNow("g", {
      channel: "c",
      todos: [{ id: "1", text: "Read", active_form: null, status: "pending" }],
      todos_at: 7,
    });
    assert.deepEqual(
      [listed.todos, listed.todos_at],
      [[{ id: "1", text: "Read", active_form: null, status: "pending" }], 7],
    );
  });
});
describe("the pane's streams", () => {
  const home = {
    gatherers: [{ name: "g", agents: [{ channel: "a", status: "idle" }] }],
    harness_info: { claude: { label: "Claude Code" } },
    harness_default: "claude",
    terminals: true,
  };

  async function next(s: Streamed): Promise<Row> {
    const it = s.items[Symbol.asyncIterator]();
    return (await it.next()).value as Row;
  }

  it("agents.view: a cold pane reads the avatar only after the scoped agent read succeeds", async () => {
    const { p } = parts({
      calls: {
        home_records: ({ group, agents }) => {
          assert.deepEqual(agents, ["a"]);
          return group === "g" ? [{ channel: "a", status: "idle" }] : [];
        },
      },
      home: () => assert.fail("opening an agent must not build Home"),
    });
    const avatar = { avatar: "animal/cat", avatar_hue: "red", avatar_motion: "wave", avatar_hello: "meow" };
    const looked: string[][] = [];
    p.avatar = (group, actor) => {
      looked.push([group, actor]);
      return avatar;
    };
    const pane = new Pane(p);
    async function first(group: string) {
      const s = (await pane.answers()["agents.view"](ctx(), { group, channel: "a", actor: true })) as Streamed;
      const it = s.items[Symbol.asyncIterator]();
      try {
        return (await it.next()).value;
      } finally {
        await it.return?.();
      }
    }
    assert.deepEqual(await first("other"), { actor: null });
    assert.deepEqual(looked, []);
    assert.deepEqual(await first("g"), { actor: { channel: "a", status: "idle", ...avatar } });
    assert.deepEqual(looked, [["g", "a"]]);
  });

  it("agents.view: the agent as the home lists it first, then the harnesses, then its detail; a change told", async () => {
    let status = "idle";
    const { p, watches } = parts({
      calls: {
        session: () => ({ gatherer: "g" }),
        detail: () => ({ calls: [] }),
        home_records: (a) => {
          assert.deepEqual(a.agents, ["a"]);
          return [{ channel: "a", status }];
        },
      },
      cached: () => ({ ...home, gatherers: [{ name: "g", agents: [{ channel: "a", status }] }] }),
    });
    const ac = new AbortController();
    const c = { ...ctx(), signal: ac.signal };
    const s = (await new Pane(p).answers()["agents.view"](c, { channel: "a", actor: true, detail: true })) as Streamed;
    const it = s.items[Symbol.asyncIterator]();
    assert.deepEqual((await it.next()).value, { actor: { channel: "a", status: "idle" } });
    assert.deepEqual((await it.next()).value, {
      harnesses: { info: { claude: { label: "Claude Code" } }, default: "claude", terminals: true },
    });
    assert.deepEqual((await it.next()).value, { detail: { calls: [] } });
    status = "running";
    watches[0].ring(true, false); // the home changed: the agent read again, its detail not
    assert.deepEqual((await it.next()).value, { actor: { channel: "a", status: "running" } });
    ac.abort();
    s.cancel?.();
    assert.equal((await it.next()).done, true);
    await assert.rejects(
      Promise.resolve(new Pane(p).answers()["agents.view"](ctx(), { channel: "a" })),
      /neither `detail` nor `actor`/,
    );
  });

  it("agents.now: its record as the home lists it, null for none, then each change", async () => {
    let terminal = false;
    const { p, watches } = parts({
      calls: {
        session: () => ({ gatherer: "g" }),
        agent_now: (a) => {
          if (a.agent !== "a") throw refused("not_found", "no agent");
          return { terminal: { open: terminal } };
        },
      },
      home: () => {
        throw new Error("a pane must not read the home");
      },
    });
    const pane = new Pane(p);
    const s = (await pane.answers()["agents.now"](ctx(), { channel: "a" })) as Streamed;
    const it = s.items[Symbol.asyncIterator]();
    const first = (await it.next()).value as Row;
    assert.equal(((first.now as Row).terminal as Row).open, false);
    terminal = true;
    watches[0].ring(true, true);
    const then = (await it.next()).value as Row;
    assert.equal(((then.now as Row).terminal as Row).open, true);
    const none = (await pane.answers()["agents.now"](ctx(), { channel: "zz", group: "g" })) as Streamed;
    assert.deepEqual(await next(none), { now: null });
  });
});

describe("the public agents.* calls", () => {
  it("send to an attached agent as the app; to the group's coordinator agent, started", async () => {
    const sent: unknown[] = [];
    const { p } = parts();
    p.apps.sendAgent = async (app, _i, channel, text) => void sent.push(["attached", app, channel, text]);
    p.apps.messenger.send = async (group, channel, text, sender) =>
      void sent.push(["any", group, channel, text, sender]);
    const calls = new Calls(p, new Pane(p)).answers();
    const inst = { id: "i", app: "scribe", gatherer: "g", folder: "/w" };
    const app = ctx(inst, { message_agents: true, message_actors: true }, false, "scribe");
    assert.deepEqual(await calls["agents.send"](app, { channel: "c-attached", text: "hi" }), {
      channel: "c-attached",
      agent: "c-attached", // (1.25) the agent both ways
    });
    assert.deepEqual(await calls["agents.send"](app, { channel: "gatherer", text: "lead" }), {
      channel: "coord",
      agent: "coord",
    });
    await assert.rejects(Promise.resolve(calls["agents.send"](app, { channel: "x", text: " " })), {
      message: "agents.send: what to say?",
    });
    assert.deepEqual(sent, [
      ["attached", "scribe", "c-attached", "hi"],
      ["any", "g", "coord", "lead", "scribe"],
    ]);
  });

  it("start an agent with its own executor, opened before they answer, where its harness has a machine part", async () => {
    const opened: Row[] = [];
    let machine = true;
    const { p, asked } = parts({
      calls: {
        start: () => ({ agent: "new1", v: 1, machine }),
        session: (a) => ({ session_id: a.agent, gatherer: "g", cwd: "/w", harness: "claude" }),
      },
    });
    const where: unknown[] = [];
    p.ownExecutor = async (row, at) => void (opened.push(row), where.push(at));
    const create = answers(p)["agents.create"];
    assert.deepEqual(await create(ctx(), { group: "g", cwd: "/w" }), {
      session_id: "new1",
      gatherer: "g",
      cwd: "/w",
      harness: "claude",
    });
    assert.equal((asked[0][1].spec as Row).harness, ""); // (none named: the home's default)
    assert.deepEqual(opened, [{ session_id: "new1", gatherer: "g", cwd: "/w", harness: "claude" }]);
    machine = false; // (a harness that runs its own tools: none)
    await create(ctx(), { group: "g", cwd: "/w", harness: "antigravity" });
    assert.equal(opened.length, 1);
    machine = true; // an app's actor of the group, unattached: its executor before its first message
    const sent: string[] = [];
    p.apps.messenger.send = async (_g, channel) => void sent.push(`sent ${channel} after ${opened.length}`);
    const inst = { id: "i", app: "scribe", gatherer: "g", folder: os.tmpdir() };
    const app = ctx(inst, { message_actors: true }, false, "scribe");
    await new Calls(p, new Pane(p)).answers()["agents.start"](app, { text: "hi", attach: false });
    assert.deepEqual(opened.at(-1), { gatherer: "g", session_id: "new1", cwd: fs.realpathSync(os.tmpdir()) });
    assert.deepEqual(sent, ["sent new1 after 2"]);
    assert.deepEqual(where, [
      { machine: null, folder: null },
      { machine: null, folder: null },
    ]); // (This Mac, its own folder) -- or as a start says
    await openExecutor(p, { session_id: "new2", gatherer: "g", cwd: "/w" }, "vm", "/far");
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "/far" });
  });

  it("returns a launcher session while the local executor is opening", async () => {
    let opened!: () => void;
    const { p } = parts({
      calls: {
        start: () => ({ agent: "local", v: 1, machine: true }),
        session: () => ({ session_id: "local", gatherer: "g" }),
      },
    });
    p.ownExecutor = () => new Promise<void>((resolve) => (opened = resolve));
    const session = await answers(p)["agents.create"](ctx(null, {}, true, "launcher"), { group: "g" });
    assert.deepEqual(session, { session_id: "local", gatherer: "g" });
    const ready = executorOpening("local");
    assert.ok(ready);
    opened();
    await ready;
    assert.equal(executorOpening("local"), undefined);
  });

  it("agents.executor: an agent's own executor moved, the executor placed on its machine first where it is not", async () => {
    const { p } = parts({
      calls: { session: (a) => (a.agent === "c1" ? { session_id: "c1", gatherer: "g", cwd: "/w" } : null) },
    });
    const moved: [Row, unknown][] = [];
    const placed: string[] = [];
    let onVm = false;
    p.moveExecutor = async (row, where) => {
      if (where.machine === "vm" && !onVm) throw new AppError("Executor is not on machine vm yet", 409);
      moved.push([row, where]);
      return { id: "x2", app: "executor", gatherer: "g", folder: where.folder, agent: "c1" };
    };
    p.place = async (app, machine) => void (placed.push(`${app} on ${machine}`), (onVm = true));
    const move = (a: Row) => Promise.resolve(executorAnswers(p)["agents.executor"](ctx(), a));
    // This Mac: none placed
    assert.deepEqual(await move({ group: "g", channel: "c1", machine: "local", folder: "/w/b" }), {
      id: "x2",
      app: "executor",
      gatherer: "g",
      folder: "/w/b",
      agent: "c1",
    });
    assert.deepEqual(moved.at(-1), [
      { session_id: "c1", gatherer: "g", cwd: "/w" },
      { machine: null, folder: "/w/b" },
    ]);
    // another machine where the executor is not yet: placed there, then opened -- once
    await move({ group: "g", channel: "c1", machine: "vm", folder: "~/w" });
    await move({ group: "g", channel: "c1", machine: "vm", folder: "~/x" });
    assert.deepEqual(placed, ["executor on vm"]);
    assert.deepEqual(moved.at(-1)?.[1], { machine: "vm", folder: "~/x" });
    // refused: a folder that is no full path, an agent of another group or none, the machine's own refusal
    await assert.rejects(move({ group: "g", channel: "c1", machine: "vm", folder: "w" }), { status: 400 });
    await assert.rejects(move({ group: "h", channel: "c1", machine: "local", folder: "/w" }), { status: 404 });
    await assert.rejects(move({ group: "g", channel: "c9", machine: "local", folder: "/w" }), { status: 404 });
    p.moveExecutor = async () => {
      throw new AppError("Executor: machine vm is unreachable since 2026-12-04T10:00:00.000Z", 503, "gone");
    };
    await assert.rejects(move({ group: "g", channel: "c1", machine: "vm", folder: "/w" }), {
      status: 503,
      message: /unreachable/,
    });
    assert.equal(moved.length, 3);
  });

  it("refuse Esc with no terminal of the platform's, while it starts, and while it is idle", async () => {
    let row: Row = { session_id: "a", terminal: false };
    let code = "idle";
    const typed: unknown[] = [];
    const { p } = parts({
      calls: { session: () => row, state: () => ({ code }), type: (a) => void typed.push(a.data) },
    });
    const calls = new Calls(p, new Pane(p)).answers();
    const esc = () => Promise.resolve(calls["agents.interrupt"](ctx(), { channel: "a" }));
    await assert.rejects(esc(), { status: 404 });
    row = { session_id: "a", terminal: true, status: "starting" };
    await assert.rejects(esc(), { status: 409, kind: "busy" });
    row = { session_id: "a", terminal: true, status: "idle", sent: [{ at: 990 }] };
    assert.equal(await esc(), null); // a message sent 10 s ago opens its turn
    row = { session_id: "a", terminal: true, status: "idle", sent: [{ at: 900 }] };
    await assert.rejects(esc(), /not at work/);
    code = "running";
    assert.equal(await esc(), null);
    assert.deepEqual(typed, ["Gw==", "Gw=="]);
  });
});

describe("an argument read", () => {
  it("a number and bytes: what is not one refused, a caller's mistake", () => {
    assert.equal(decimal("2.5"), 2.5);
    assert.equal(decimal(true), 1);
    assert.throws(() => decimal("x"), { name: "ValueError", message: 'not a number: "x"' });
    assert.deepEqual([...bytesOf([1, 2])], [1, 2]);
    assert.throws(() => bytesOf("x"), { name: "ValueError", message: 'not bytes: "x"' });
    assert.throws(() => bytesOf([300]), { name: "ValueError" });
  });
});

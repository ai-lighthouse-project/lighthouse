// (app protocol 1.25, DESIGN.md "Agent, not actor") What the platform hands an app names an agent `agent` beside
// `channel`, the same id: agents.list's rows, agents.states' items, an event an app reads, a tool's caller, attached
// and detached -- and what an app hands back (a caller) may name it either way, both only alike.
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { Calls } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { Backend } from "../src/apps/backends/backend.ts";
import { readEvents } from "../src/apps/events.ts";
import type { BackendProcess } from "../src/apps/backends/process.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import { callerAgent, callerDict } from "../src/interfaces/apps.ts";
import type { CallContext, Streamed } from "../src/interfaces/dispatch.ts";

type Row = Record<string, unknown>;

const inst = { id: "i", app: "desk", gatherer: "g", folder: "/w" };

function desk(signal: AbortSignal = new AbortController().signal): CallContext {
  return {
    who: {
      name: "desk",
      manifest: { name: "desk", label: "Desk", capabilities: { actors: true } },
      firstParty: false,
      instanced: true,
      serves: null,
    },
    instance: inst,
    seat: "s",
    panel: null,
    signal,
  } as unknown as CallContext;
}

function parts(): AgentsParts {
  return {
    home: { read: async () => ({ gatherers: [{ name: "g", agents: [{ channel: "c1", name: "Ann" }] }] }) },
    attached: () => ["c1"],
    now: () => Date.now() / 1000,
    agents: { call: async (op: string) => (op === "state" ? { status: "idle", turn_over: true } : null) },
    apps: { ownAgents: { ofInstance: () => [] } },
  } as unknown as AgentsParts;
}

describe("(1.25) an answer names its agent `agent` beside `channel`", () => {
  it("agents.list's rows and agents.states' items", async () => {
    const p = parts();
    const calls = new Calls(p, new Pane(p)).answers();
    const rows = (await calls["agents.list"](desk(), {})) as Row[];
    assert.deepEqual(
      rows.map((r) => [r.channel, r.agent]),
      [["c1", "c1"]],
    );
    const stop = new AbortController();
    const states = (await calls["agents.states"](desk(stop.signal), {})) as Streamed;
    const it = states.items[Symbol.asyncIterator]();
    const first = (await it.next()).value as Row;
    assert.deepEqual([first.channel, first.agent], ["c1", "c1"]);
    assert.equal((first.state as Row).name, "Ann"); // (its state, as before)
    stop.abort();
    await it.return?.(undefined);
  });

  it("an event an app reads: the agent it is of, its properties as stored; null for one of no agent's", async () => {
    const appEvents = async () => [
      { row: 2, type: "desk.note", at: "t", agent: "c1", payload: {}, properties: { channel: "c1", app: "desk" } },
      { row: 3, type: "desk.note", at: "t", agent: null, payload: {}, properties: { app: "desk" } },
    ];
    const got = await readEvents(appEvents, inst, ["desk.note"], 0, null, [], 10);
    assert.deepEqual(
      got.map((e) => [e.row_id, e.agent, (e.properties as Row).channel ?? null]),
      [
        [2, "c1", "c1"],
        [3, null, null],
      ],
    );
  });

  it("a tool's caller, both ways; one handed back read either way, both only alike", () => {
    assert.deepEqual(callerDict({ channel: "c1", gatherer: "g" }), {
      channel: "c1",
      agent: "c1",
      gatherer: "g",
      harness: null,
      folder: null,
    });
    assert.deepEqual(callerDict({ channel: null, gatherer: "g", panel: "p1" }), {
      channel: null,
      agent: null,
      gatherer: "g",
      harness: null,
      folder: null,
      panel: "p1",
    });
    assert.equal(callerAgent({ channel: "c1" }), "c1");
    assert.equal(callerAgent({ agent: "c1" }), "c1");
    assert.equal(callerAgent({ channel: "c1", agent: "c1" }), "c1");
    assert.equal(callerAgent({ channel: null }), null);
    assert.throws(() => callerAgent({ channel: "c1", agent: "c2" }), /two agents/);
  });

  it("attached and detached tell the app the agent both ways", async () => {
    const told: [string, Row][] = [];
    const b = new Backend("desk", {} as BackendProcess, () => {
      throw new Error("no file");
    });
    (b as unknown as { value: (call: string, args: Row) => Promise<unknown> }).value = async (call, args) => {
      told.push([call, args]);
      return null;
    };
    const instance = { ...inst, title: "", data: {}, name: "" };
    await b.attached(instance, "c1");
    await b.detached(instance, "c1");
    assert.deepEqual(
      told.map(([call, a]) => [call, a.channel, a.agent]),
      [
        ["attached", "c1", "c1"],
        ["detached", "c1", "c1"],
      ],
    );
  });
});

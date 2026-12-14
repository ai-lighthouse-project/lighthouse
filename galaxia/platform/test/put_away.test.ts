// Agents' processes put away when left unused (agents/put_away.ts): a saved actor's after REST_SECONDS, any other's
// after IDLE_REST_SECONDS, a coordinator agent's only once saved -- and none at work, in the background, asking, queued,
// shown in a pane, or a process the platform does not run. The agent service is a fake answering `sessions`,
// `home_records` and `put_away` as AgentAPI does, each `put_away` kept to be looked at.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { IDLE_REST_CHECK, IDLE_REST_SECONDS, REST_SECONDS, Rest, restFor, resting } from "../src/agents/put_away.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import type { SavedMarks } from "../src/interfaces/relationships.ts";

type Row = Record<string, unknown>;
const NOW = 1_800_000_000;
const G = "default";

/** A session the platform runs, started `ago` seconds before NOW, and its record as `home_records` reads it. */
function agent(id: string, ago: number, more: { session?: Row; record?: Row } = {}): { session: Row; record: Row } {
  const session = { session_id: id, gatherer: G, pid: 4242, since: NOW - ago, typed: 0, status: "terminal" };
  Object.assign(session, more.session || {});
  const record = { channel: id, status: "idle", last: NOW - ago, session, ...(more.record || {}) };
  return { session, record };
}

/** The fake agent service over `agents`: what `put_away` was asked, `[agent, unused_since]` each. */
function service(agents: { session: Row; record: Row }[]): {
  calls: AgentCalls;
  put: [string, number][];
  read: string[][];
} {
  const put: [string, number][] = [];
  const read: string[][] = [];
  const calls: AgentCalls = {
    async call(op, args = {}) {
      if (op === "sessions") return agents.map((a) => a.session);
      if (op === "home_records") {
        const ids = args.agents as string[];
        read.push(ids);
        return agents.filter((a) => ids.includes(String(a.session.session_id))).map((a) => a.record);
      }
      if (op === "put_away") {
        put.push([String(args.agent), Number(args.unused_since)]);
        return true;
      }
      throw new Error(`unexpected ${op}`);
    },
    feed() {
      throw new Error("no feeds");
    },
  };
  return { calls, put, read };
}

const saving = (...ids: string[]): SavedMarks => ({ [G]: Object.fromEntries(ids.map((id) => [id, "2026-12-14"])) });

describe("restFor", () => {
  it("gives a saved actor REST_SECONDS, a coordinator agent not saved none, and any other IDLE_REST_SECONDS", () => {
    const saved = saving("s1", "was");
    assert.equal(restFor(saved[G], { session_id: "s1" }), REST_SECONDS);
    assert.equal(restFor(saved[G], { session_id: "renamed", started_as: "was" }), REST_SECONDS);
    assert.equal(restFor(saved[G], { session_id: "plain" }), IDLE_REST_SECONDS);
    assert.equal(restFor(undefined, { session_id: "plain" }), IDLE_REST_SECONDS);
    assert.equal(restFor(saved[G], { session_id: "boss", role: "coordinator" }), null);
    assert.equal(restFor(saving("boss")[G], { session_id: "boss", role: "coordinator" }), REST_SECONDS);
  });
});

describe("resting", () => {
  it("puts away an idle agent unused for its time, each with how long", () => {
    const old = agent("old", IDLE_REST_SECONDS);
    const fresh = agent("fresh", IDLE_REST_SECONDS - 1);
    const saved = agent("saved", REST_SECONDS);
    const home = { saved: saving("saved"), gatherers: [{ name: G, agents: [old.record, fresh.record, saved.record] }] };
    assert.deepEqual(resting(home, new Set(), NOW), [
      { agent: "old", after: IDLE_REST_SECONDS },
      { agent: "saved", after: REST_SECONDS },
    ]);
  });

  it("leaves one at work, in the background, asking, queued, starting, shown, a coordinator, or with no process", () => {
    const long = IDLE_REST_SECONDS * 4;
    const agents = [
      agent("running", long, { record: { status: "running" } }),
      agent("background", long, { record: { status: "background", background: [{ id: "b1" }] } }),
      agent("asking", long, { record: { status: "asking" } }),
      agent("error", long, { record: { status: "error" } }),
      agent("queued", long, { session: { queued: ["next"] } }),
      agent("starting", long, { session: { status: "starting" } }),
      agent("headless-turn", long, { session: { status: "running" } }),
      agent("shown", long),
      agent("boss", long, { session: { role: "coordinator" } }),
      agent("outside", long, { session: { pid: null } }),
      agent("typed", long, { session: { typed: NOW - 60 } }),
      agent("active", long, { record: { last: NOW - 60 } }),
    ];
    const home = { saved: {}, gatherers: [{ name: G, agents: agents.map((a) => a.record) }] };
    assert.deepEqual(resting(home, new Set(["shown"]), NOW), []);
  });
});

describe("Rest", () => {
  it("puts away an idle agent left unused for half an hour, kept to resume, and asks the agent service since when", async () => {
    const f = service([agent("old", IDLE_REST_SECONDS + 5), agent("recent", 600)]);
    const rest = new Rest(
      f.calls,
      () => ({}),
      () => NOW,
    );
    assert.deepEqual(await rest.check(NOW), ["old"]);
    assert.deepEqual(f.put, [["old", NOW - IDLE_REST_SECONDS]]);
    assert.deepEqual(f.read, [["old"]]); // only the one that may be due is read
  });

  it("looks at the ones not saved once an IDLE_REST_CHECK, the saved ones every look", async () => {
    const f = service([agent("old", IDLE_REST_SECONDS * 2), agent("saved", REST_SECONDS * 2)]);
    const rest = new Rest(
      f.calls,
      () => saving("saved"),
      () => NOW,
    );
    assert.deepEqual(await rest.check(NOW), ["old", "saved"]);
    f.put.length = 0;
    assert.deepEqual(await rest.check(NOW + 10), ["saved"]); // (the fake has not ended it: asked again)
    assert.deepEqual(await rest.check(NOW + IDLE_REST_CHECK), ["old", "saved"]);
  });

  it("asks nothing of the agent service between wide looks when none is saved", async () => {
    const f = service([agent("recent", 60)]);
    let asked = 0;
    const counting: AgentCalls = { ...f.calls, call: (op, a) => (asked++, f.calls.call(op, a)) };
    const rest = new Rest(
      counting,
      () => ({}),
      () => NOW,
    );
    await rest.check(NOW);
    const after = asked;
    await rest.check(NOW + 10);
    assert.equal(asked, after);
  });

  it("never puts away a coordinator agent, a background task's, a question's, or one a page shows", async () => {
    const long = IDLE_REST_SECONDS * 4;
    const f = service([
      agent("boss", long, { session: { role: "coordinator" } }),
      agent("background", long, { record: { status: "background" } }),
      agent("asking", long, { record: { status: "asking" } }),
      agent("shown", long),
    ]);
    const rest = new Rest(
      f.calls,
      () => ({}),
      () => NOW,
      () => [[G, "shown"]],
    );
    assert.deepEqual(await rest.check(NOW), []);
    assert.deepEqual(f.put, []);
  });

  it("never puts away one idle with a question its terminal shows once its turn is over, saved or not", async () => {
    const long = IDLE_REST_SECONDS * 4;
    const dialog = { title: "Question", question: "Which one?", options: ["A", "B"], since: NOW - long };
    const f = service([
      agent("dialog", long, { session: { shown: dialog } }), // the driver's, no hook's: its status stays idle
      agent("saved-dialog", long, { session: { shown: dialog } }),
      agent("hook-ask", long, { record: { asking: { kind: "question", async: true, id: "q1" } } }),
    ]);
    const rest = new Rest(
      f.calls,
      () => saving("saved-dialog"),
      () => NOW,
    );
    assert.deepEqual(await rest.check(NOW), []);
    assert.deepEqual(f.put, []);
  });

  it("never puts away one idle with a task it left running once its work was done (a server), saved or not", async () => {
    const long = IDLE_REST_SECONDS * 4;
    const server = { id: "b1", kind: "bash", label: "npm run dev", started: NOW - long, waited_on: false };
    const f = service([
      agent("server", long, { record: { background: [server] } }), // status idle: not waited on
      agent("saved-server", long, { record: { background: [server] } }),
      agent("plain", long),
    ]);
    const rest = new Rest(
      f.calls,
      () => saving("saved-server"),
      () => NOW,
    );
    assert.deepEqual(await rest.check(NOW), ["plain"]);
  });

  it("puts away a saved coordinator agent as any saved actor", async () => {
    const f = service([agent("boss", REST_SECONDS, { session: { role: "coordinator" } })]);
    const rest = new Rest(
      f.calls,
      () => saving("boss"),
      () => NOW,
    );
    assert.deepEqual(await rest.check(NOW), ["boss"]);
    assert.deepEqual(f.put, [["boss", NOW - REST_SECONDS]]);
  });
});

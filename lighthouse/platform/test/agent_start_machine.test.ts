// agents.create on a machine picked (the Sidebar's "+" line, its machine drop-down): the new agent's own executor
// opened on that machine at its folder there, the executor placed on the machine first where it is not yet (as
// agents.executor does); where it can't be put there -- a folder that is no full path, the machine's own refusal, a
// harness with no machine part -- the start refused and the new agent, which never started, forgotten.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { answers } from "../src/agents/starts.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import { AppError, type CallContext } from "../src/interfaces/dispatch.ts";

type Row = Record<string, unknown>;

function createFromSidebar(p: AgentsParts) {
  const context: CallContext = {
    who: {
      name: "sidebar",
      manifest: { name: "sidebar", label: "Sidebar", capabilities: { organize: true } },
      firstParty: true,
      instanced: true,
      serves: null,
    },
    instance: null,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  };
  const create = answers(p)["agents.create"];
  return (args: Row) => Promise.resolve(create(context, { group: "g", cwd: "/w/proj", ...args }));
}

/** What start() reads of agents/' parts: the agent layer (its start, session and discard, each call kept), the
 * executor opened for an agent, an app placed on a machine. */
function parts(machinePart: () => boolean) {
  const asked: [string, Row][] = [];
  const where: unknown[] = [];
  const placed: string[] = [];
  let onVm = false;
  const calls: Record<string, (a: Row) => unknown> = {
    start: () => ({ agent: "new1", v: 1, machine: machinePart() }),
    session: (a) => ({ session_id: a.agent, gatherer: "g", cwd: "/w/proj", harness: "claude" }),
    discard: () => null,
  };
  const p = {
    agents: {
      call: async (op: string, args: Row = {}) => {
        asked.push([op, args]);
        return calls[op](args);
      },
    },
    ownExecutor: async (_row: Row, at?: { machine?: string | null; folder?: string | null }) => {
      if (at?.machine === "vm" && !onVm) throw new AppError("Executor is not on machine vm yet", 409);
      where.push(at);
      return { id: "x1" };
    },
    place: async (app: string, m: string) => void (placed.push(`${app} on ${m}`), (onVm = true)),
    say: () => undefined,
  } as unknown as AgentsParts;
  return { p, asked, where, placed };
}

describe("agents.create on a machine picked", () => {
  it("opens its executor there, placed first; where it can't be, refused and the new agent forgotten", async () => {
    let machinePart = true;
    const { p, asked, where, placed } = parts(() => machinePart);
    const create = createFromSidebar(p);
    const forgotten = () => asked.filter(([op]) => op === "discard").map(([, a]) => a.agent);
    // this one ("local", as none): its own folder, or the one named
    await create({ machine: "local" });
    await create({ machine: "local", folder: "/w/other" });
    assert.deepEqual(where, [
      { machine: null, folder: null },
      { machine: null, folder: "/w/other" },
    ]);
    // another: placed there first, once; at the folder named, else its folder's last part under the home there
    await create({ machine: "vm", folder: "~/elsewhere" });
    await create({ machine: "vm" });
    assert.deepEqual(placed, ["executor on vm"]);
    assert.deepEqual(where.slice(2), [
      { machine: "vm", folder: "~/elsewhere" },
      { machine: "vm", folder: "~/proj" },
    ]);
    assert.deepEqual(forgotten(), []);
    // refused: a folder that is no full path (before any start); the machine's own refusal, a harness with no machine
    // part -- each new agent forgotten
    const starts = () => asked.filter(([op]) => op === "start").length;
    const before = starts();
    await assert.rejects(create({ machine: "vm", folder: "proj" }), { status: 400 });
    assert.equal(starts(), before);
    p.ownExecutor = async () => {
      throw new AppError("Executor: machine vm is unreachable since 2026-12-04T10:00:00.000Z", 503, "gone");
    };
    await assert.rejects(create({ machine: "vm" }), { status: 503, message: /unreachable/ });
    machinePart = false;
    await assert.rejects(create({ machine: "vm", harness: "antigravity" }), {
      status: 400,
      message: /this machine only/,
    });
    assert.deepEqual(forgotten(), ["new1", "new1"]);
  });

  it("(32.3d1) a client picked takes the run too, at the folder it resolved; a backend-only client keeps it here", async () => {
    const { p, asked, where } = parts(() => true);
    let refusal: string | null = null;
    const layer = p.agents.call;
    p.agents.call = async (op: string, args: Row = {}) => {
      if (op === "start" && refusal !== null) {
        asked.push([op, args]);
        throw Object.assign(new Error(refusal), { name: "RpcError", kind: "invalid" });
      }
      if (op === "session" && asked.some(([o, a]) => o === "start" && (a.spec as Row).machine === "mac1"))
        return { session_id: args.agent, gatherer: "g", cwd: "/Users/u/proj", harness: "claude", machine: "mac1" };
      return layer(op, args);
    };
    p.isClient = (name) => name === "mac1";
    p.place = async () => undefined;
    p.ownExecutor = async (_row: Row, at?: { machine?: string | null; folder?: string | null }) => {
      where.push(at);
      return { id: "x1" };
    };
    const create = createFromSidebar(p);
    const specs = () => asked.filter(([op]) => op === "start").map(([, a]) => a.spec as Row);
    // a client: the StartSpec's machine, its cwd the folder there (its last part under the home there, or the one
    // named); its executor at the folder the client resolved
    await create({ machine: "mac1" });
    await create({ machine: "mac1", folder: "~/elsewhere" });
    assert.deepEqual(
      specs().map((s) => [s.machine, s.cwd]),
      [
        ["mac1", "~/proj"],
        ["mac1", "~/elsewhere"],
      ],
    );
    assert.deepEqual(where.slice(-2), [
      { machine: "mac1", folder: "/Users/u/proj" },
      { machine: "mac1", folder: "/Users/u/proj" },
    ]);
    // a backend-only client (not dialed in): its run here, in its folder here, as before; only its executor there
    await create({ machine: "vm" });
    assert.deepEqual([specs().at(-1)?.machine, specs().at(-1)?.cwd], [undefined, "/w/proj"]);
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "~/proj" });
    // the client's refusals -- a harness that can't run there, a client with no window -- said as they are: no
    // executor opened, and never a start on this machine instead
    const opened = where.length;
    for (const why of [
      "Antigravity can't run on another machine yet: Claude Code and Codex can. Start it here, or on mac1 with one " +
        "of those",
      "mac1 has no window onto its server (a client started with --no-window, or its window stopped): an agent's " +
        "tools reach the server through it",
    ]) {
      refusal = why;
      const n = specs().length;
      await assert.rejects(create({ machine: "mac1", harness: "antigravity" }), { status: 400, message: why });
      assert.equal(specs().length, n + 1, "one start, the client's: none here after it");
      assert.equal(specs().at(-1)?.machine, "mac1");
    }
    assert.equal(where.length, opened);
  });

  it("(34b) its commands on another instance than where it runs: its executor there, its run where `machine` says", async () => {
    const { p, asked, where } = parts(() => true);
    const layer = p.agents.call;
    p.agents.call = async (op: string, args: Row = {}) => {
      if (op === "session" && asked.some(([o, a]) => o === "start" && (a.spec as Row).machine === "mac1"))
        return { session_id: args.agent, gatherer: "g", cwd: "/Users/u/proj", harness: "claude", machine: "mac1" };
      return layer(op, args);
    };
    p.isClient = (name) => name === "mac1";
    p.place = async () => undefined;
    p.ownExecutor = async (_row: Row, at?: { machine?: string | null; folder?: string | null }) => {
      where.push(at);
      return { id: "x1" };
    };
    const create = createFromSidebar(p);
    const specs = () => asked.filter(([op]) => op === "start").map(([, a]) => a.spec as Row);
    const ran = () => [specs().at(-1)?.machine, specs().at(-1)?.cwd];
    // its run here, its commands on a full client or a backend-only one: its executor there, at its folder's last part
    await create({ commands_on: "mac1" });
    assert.deepEqual(ran(), [undefined, "/w/proj"]);
    assert.deepEqual(where.at(-1), { machine: "mac1", folder: "~/proj" });
    await create({ commands_on: "vm" });
    assert.deepEqual(ran(), [undefined, "/w/proj"]);
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "~/proj" });
    // here named for both: as none named
    await create({ machine: "local", commands_on: "local" });
    assert.deepEqual(where.at(-1), { machine: null, folder: null });
    // its run on a client, its commands here (at its folder here, not the client's) or on another instance
    await create({ machine: "mac1", commands_on: "local" });
    assert.deepEqual(ran(), ["mac1", "~/proj"]);
    assert.deepEqual(where.at(-1), { machine: null, folder: "/w/proj" });
    await create({ machine: "mac1", commands_on: "vm" });
    assert.deepEqual(ran(), ["mac1", "~/proj"]);
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "~/proj" });
    // the same client named for both: as `machine` alone (the folder the client resolved)
    await create({ machine: "mac1", commands_on: "mac1" });
    assert.deepEqual(where.at(-1), { machine: "mac1", folder: "/Users/u/proj" });
    // beside a plain machine (where its commands run already): refused before anything starts, saying why
    const n = specs().length;
    await assert.rejects(create({ machine: "vm", commands_on: "mac1" }), {
      status: 400,
      message: /vm is a backend-only client: an agent runs on this Lighthouse or a full client/,
    });
    assert.equal(specs().length, n);
  });

  it("(1.28) commands_folder: its commands' executor opens at the folder picked there, not the last part of its folder", async () => {
    const { p, asked, where } = parts(() => true);
    const layer = p.agents.call;
    p.agents.call = async (op: string, args: Row = {}) => {
      if (op === "session" && asked.some(([o, a]) => o === "start" && (a.spec as Row).machine === "mac1"))
        return { session_id: args.agent, gatherer: "g", cwd: "/Users/u/proj", harness: "claude", machine: "mac1" };
      return layer(op, args);
    };
    p.isClient = () => false;
    p.place = async () => undefined;
    p.ownExecutor = async (_row: Row, at?: { machine?: string | null; folder?: string | null }) => {
      where.push(at);
      return { id: "x1" };
    };
    const create = createFromSidebar(p);
    const specs = () => asked.filter(([op]) => op === "start").map(([, a]) => a.spec as Row);
    // its commands on another machine, at the folder the start box's Browse… picked there
    await create({ commands_on: "vm", commands_folder: "/srv/work/proj" });
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "/srv/work/proj" });
    await create({ commands_on: "vm", commands_folder: "~/work/proj" });
    assert.deepEqual(where.at(-1), { machine: "vm", folder: "~/work/proj" });
    // its folder here is untouched: the agent runs where it was started
    assert.equal(specs().at(-1)?.cwd, "/w/proj");
    // without commands_on, or with a folder that is not a full path: refused before anything starts
    const n = specs().length;
    await assert.rejects(create({ commands_folder: "/srv/x" }), { status: 400, message: /commands_folder/ });
    await assert.rejects(create({ commands_on: "vm", commands_folder: "relative/x" }), {
      status: 400,
      message: /full path/,
    });
    assert.equal(specs().length, n);
    // commands_on This Mac: its commands are at the agent's own folder, so a folder for them is refused, not dropped
    await assert.rejects(create({ commands_on: "local", commands_folder: "/srv/x" }), {
      status: 400,
      message: /commands_on local/,
    });
    assert.equal(specs().length, n);
  });

  it("(1.28) commands_folder on a launch another Lighthouse takes is refused before the peer callback is ever invoked; an ordinary peer launch still goes to it", async () => {
    const { p, asked } = parts(() => true);
    const peerCalls: unknown[] = [];
    p.launchAgentThere = async (launch: Row) => {
      peerCalls.push(launch);
      return { session_id: "peer-1" };
    };
    const create = createFromSidebar(p);
    const specs = () => asked.filter(([op]) => op === "start").map(([, a]) => a.spec as Row);
    const n = specs().length;
    await assert.rejects(create({ machine: "lighthouse:peer", commands_on: "vm", commands_folder: "/srv/x" }), {
      status: 400,
      message: /commands_folder: a launch on another Lighthouse/,
    });
    assert.equal(peerCalls.length, 0, "the peer callback is never invoked for the refused combination");
    assert.equal(specs().length, n, "nothing started here");
    // an ordinary peer launch, with no commands folder, is still handed to the peer
    assert.deepEqual(await create({ machine: "lighthouse:peer", cwd: "/w/proj" }), { session_id: "peer-1" });
    assert.equal(peerCalls.length, 1);
  });
});

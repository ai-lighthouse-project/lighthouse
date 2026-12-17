// (2026-12-10) An agent's status timers (agents/timers.ts, lighthouse_timer): set, listed and cancelled; each due one
// telling its agent what runs for it -- its programs, its commands and what each printed since the last note, its
// calls of apps' tools being answered -- as the lighthouse app's `timer` note; ended after its last, once nothing (or none
// of `about`) runs, or once its agent is closed; tried again where it could not be told; kept in a file and armed again
// by the next platform (a restart). And lighthouse_timer as the agents' tools give it and route it (tools.ts, timer_host.ts),
// and the calls being answered as flights.ts tells them.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Flights } from "../src/agents/flights.ts";
import { TIMER, Timers, type Running, type Timer, type TimerParts } from "../src/agents/timers.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { AG_TOOL_NAMES } from "../src/agents/told.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { parts, ROWS, text } from "./agent_tools_parts.ts";

const MIN = 60_000;
const WHO = { agent: "c1", group: "g", channel: "c1" };
const said = (r: ToolResult) => (r.content[0] as { text: string }).text;

/** A clock, what runs, what each printed, and the notes told -- a timer's world, the test's to move. */
function world(o: { file?: string | null; closed?: boolean } = {}) {
  let now = 1_000_000;
  const runs: Running = { programs: [], commands: [], calls: [] };
  const printed: Record<string, string> = {};
  const notes: { text: string; said: Record<string, unknown>; at: number }[] = [];
  let failing = false;
  const p: TimerParts = {
    file: o.file ?? null,
    now: () => now,
    running: async () => (o.closed ? null : runs),
    output: async (_t: Timer, id: string, after: number) => {
      const all = printed[id];
      return all === undefined ? null : { output: all.slice(after), next: all.length };
    },
    tell: async (_t, words, s) => {
      if (failing) throw new Error("the agent service is not up");
      notes.push({ text: words, said: s, at: now });
      return true;
    },
  };
  return {
    p,
    runs,
    printed,
    notes,
    fail: (v: boolean) => (failing = v),
    pass: (ms: number) => (now += ms),
    timers: () => new Timers(p),
  };
}

describe("timers.ts: an agent's status timers", () => {
  it("updates the pending row's due time and removes it on cancellation", async () => {
    const w = world();
    const seen: number[] = [];
    w.p.changed = (timer) => {
      seen.push(timer.at);
    };
    const t = w.timers();
    w.runs.commands.push({ id: "executor-3", command: "test", seconds: 30 });
    await t.tool(WHO, { every: 5 }, async () => w.runs);
    const first = t.forChannels([WHO.channel])[0]!.at;
    assert.deepEqual(t.forChannels(["another"]), []);
    w.pass(5 * MIN);
    await t.tick();
    const next = t.forChannels([WHO.channel])[0]!.at;
    assert.equal(next, first + 5 * MIN);
    await t.tool(WHO, { cancel: "t1" }, async () => w.runs);
    assert.deepEqual(t.forChannels([WHO.channel]), []);
    assert.deepEqual(seen, [first, next, next]);
  });

  it("sets, lists and cancels one; refuses what is not one", async () => {
    const w = world();
    const t = w.timers();
    const running = async () => w.runs;
    assert.equal(said(await t.tool(WHO, {}, running)), "You have no timers.");
    const set = await t.tool(WHO, { every: 5, note: "check the build" }, running);
    assert.equal(set.isError, false);
    assert.match(
      said(set),
      /^Timer t1 set: every 5 min, until nothing of yours runs in the background, 24 h at most\./,
    );
    assert.match(said(set), /don't wait or poll for it/);
    assert.equal(
      said(await t.tool(WHO, {}, running)),
      "Your timers:\n- t1: every 5 min, next in 5 min -- check the build",
    );
    for (const [args, why] of [
      [{ every: 5, in: 3 }, "`every` or `in`, not both"],
      [{ every: 0.5 }, "`every` is minutes, 1 to 240"],
      [{ in: 2000 }, "`in` is minutes, 1 to 1440"],
      [{ every: 5, about: ["executor-9"] }, "executor-9: no program or command of yours runs with that id"],
      [{ cancel: "t7" }, "no timer t7 of yours (yours: t1)"],
    ] as [Record<string, unknown>, string][]) {
      const got = await t.tool(WHO, args, running);
      assert.equal(got.isError, true, JSON.stringify(args));
      assert.ok(said(got).includes(why), said(got));
    }
    assert.equal(t.of("c2").length, 0); // (another agent's timers: its own)
    assert.equal(said(await t.tool(WHO, { cancel: "t1" }, running)), "Timer t1 cancelled.");
    assert.equal(t.of("c1").length, 0);
    for (let i = 0; i < 5; i++) await t.tool(WHO, { in: 10 }, running);
    assert.match(said(await t.tool(WHO, { in: 10 }, running)), /you have 5 timers already/);
  });

  it("tells what runs and what each printed since the last, every so often, then ends once nothing does", async () => {
    const w = world();
    const t = w.timers();
    w.runs.programs.push({
      id: "p1",
      description: "Run the suite",
      seconds: 30,
      timeout: 600,
      calls: 4,
      waiting: true,
      latest: "executor_run",
    });
    w.runs.commands.push({ id: "executor-3", command: "pytest -q", seconds: 90 });
    w.runs.calls.push({ tool: "browser_wait", app: "browser", label: "the export to finish", seconds: 200 });
    w.printed["executor-3"] = Array.from({ length: 20 }, (_, i) => `line ${i + 1}`).join("\n") + "\n";
    w.printed.p1 = "";
    await t.tool(WHO, { every: 5, note: "check the build" }, async () => w.runs);
    w.pass(4 * MIN);
    await t.tick();
    assert.equal(w.notes.length, 0); // (not due yet)
    w.pass(MIN);
    await t.tick();
    const [first] = w.notes;
    assert.deepEqual(first.said, {
      kind: "timer",
      fields: { id: "t1", summary: "1 program, 1 command, 1 call running" },
    });
    assert.ok(first.text.startsWith("(From lighthouse_timer: timer t1) You asked: check the build\n"), first.text);
    assert.ok(first.text.includes("5 min after you set this timer"), first.text);
    assert.ok(
      first.text.includes(
        '- program p1 "Run the suite": running 1 min (its time limit 10 min), 4 calls, now waiting on executor_run. Nothing printed since the last update.',
      ),
      first.text,
    );
    assert.ok(
      first.text.includes(
        "- command executor-3 `pytest -q`: running 2 min. Printed since the last update:\n    ...\n    line 9\n",
      ),
      first.text,
    );
    assert.ok(first.text.includes("    line 20"), first.text);
    assert.ok(
      first.text.includes("- browser_wait (browser): the export to finish: being answered for 3 min."),
      first.text,
    );
    assert.ok(first.text.endsWith('Next update in 5 min (lighthouse_timer with cancel "t1" stops it).'), first.text);
    w.printed["executor-3"] += "line 21\n";
    w.pass(5 * MIN);
    await t.tick();
    assert.ok(w.notes[1].text.includes("Printed since the last update:\n    line 21"), w.notes[1].text);
    assert.ok(!w.notes[1].text.includes("line 20"), w.notes[1].text); // (told before: not again)
    w.runs.programs.splice(0);
    w.runs.commands.splice(0);
    w.runs.calls.splice(0);
    w.pass(5 * MIN);
    await t.tick();
    assert.ok(w.notes[2].text.includes("Nothing of yours runs in the background now."), w.notes[2].text);
    assert.ok(
      w.notes[2].text.endsWith("This was timer t1's last update: nothing of yours runs any more."),
      w.notes[2].text,
    );
    assert.equal(t.of("c1").length, 0);
    w.pass(5 * MIN);
    await t.tick();
    assert.equal(w.notes.length, 3);
  });

  it("tells once for `in`; ends quietly once what `about` names has ended; ends for an agent closed; tries again", async () => {
    const w = world();
    const t = w.timers();
    w.runs.commands.push(
      { id: "executor-1", command: "make", seconds: 5 },
      { id: "executor-2", command: "npm run dev", seconds: 5 },
    );
    await t.tool(WHO, { in: 2 }, async () => w.runs);
    await t.tool(WHO, { every: 1, about: ["executor-1"] }, async () => w.runs);
    w.pass(MIN);
    await t.tick();
    assert.equal(w.notes.length, 1); // t2, about executor-1 alone
    assert.ok(w.notes[0].text.includes("executor-1") && !w.notes[0].text.includes("executor-2"), w.notes[0].text);
    w.runs.commands.splice(0, 1); // executor-1 ended (its own end is told the agent)
    w.pass(MIN);
    await t.tick(); // t1's once, and t2 ends with no note
    assert.equal(w.notes.length, 2);
    assert.ok(w.notes[1].text.includes("This was timer t1's last update."), w.notes[1].text);
    assert.equal(t.of("c1").length, 0);
    // could not be told now: tried again 30 s later
    await t.tool(WHO, { every: 1 }, async () => w.runs);
    w.fail(true);
    w.pass(MIN);
    await t.tick();
    assert.equal(w.notes.length, 2);
    w.fail(false);
    w.pass(20_000);
    await t.tick();
    assert.equal(w.notes.length, 2);
    w.pass(10_000);
    await t.tick();
    assert.equal(w.notes.length, 3);
    // its agent no longer one here: ended, told nothing
    const gone = world({ closed: true });
    const g = gone.timers();
    await g.tool(WHO, { every: 1 }, async () => gone.runs);
    gone.pass(MIN);
    await g.tick();
    assert.deepEqual([gone.notes.length, g.of("c1").length], [0, 0]);
  });

  it("is kept in its file, and the next platform's timers arm it again: one due meanwhile told as it starts", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-timers-"));
    try {
      const file = path.join(dir, "run", "timers.json");
      const w = world({ file });
      w.runs.commands.push({ id: "executor-1", command: "make", seconds: 5 });
      await w.timers().tool(WHO, { every: 10 }, async () => w.runs);
      assert.equal((JSON.parse(fs.readFileSync(file, "utf8")) as { timers: Timer[] }).timers.length, 1);
      w.pass(30 * MIN); // (the platform down meanwhile)
      const again = w.timers();
      assert.equal(again.of("c1").length, 1);
      await again.tick();
      assert.equal(w.notes.length, 1); // once, not three times
      assert.equal(again.of("c1")[0].at, 1_000_000 + 40 * MIN);
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("flights.ts: the calls being answered, as a timer tells them", () => {
  it("lists an agent's own, its tool as agents call it and what it was for", async () => {
    const f = new Flights();
    let done = () => {};
    const going = f.run(
      "id1",
      ROWS[0],
      "browser",
      "wait",
      true,
      () => new Promise<ToolResult>((r) => (done = () => r({ content: [], isError: false }))),
      { says: "the export to finish", seconds: 60 },
    );
    assert.deepEqual(f.of("c1", 0), [
      { tool: "browser_wait", app: "browser", label: "the export to finish", seconds: 0 },
    ]);
    assert.deepEqual([f.of("c2", 0), f.of("c1")], [[], []]); // (another's; one under 2 s)
    done();
    await going;
    assert.deepEqual(f.of("c1", 0), []);
  });
});

describe("tools.ts: lighthouse_timer, the calling agent's own", () => {
  it("is given every agent and answers as its caller's", async () => {
    assert.ok(AG_TOOL_NAMES.includes(TIMER));
    const { p } = parts({ rows: ROWS });
    const g = new AgentTools(p);
    assert.ok((await g.tools("g")).some((t) => t.name === TIMER));
    const set = await g.call(ROWS, "tmp-2", TIMER, { in: 3 });
    assert.equal(
      text(set),
      "Timer t1 set: once, in 3 min. Each update is a message that wakes you if your turn is over: end your turn or go on with other work -- don't wait or poll for it.",
    );
    assert.deepEqual([g.timers.of("tmp-2").length, g.timers.of("c1").length], [1, 0]); // (by the actor's id)
    assert.equal(text(await g.call(ROWS, "c1", TIMER, {})), "You have no timers.");
    g.timers.stop();
  });
});

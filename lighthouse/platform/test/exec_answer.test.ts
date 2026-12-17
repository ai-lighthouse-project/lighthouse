// (2026-12-09) A program that answers early (lighthouse.answer_now: agents/exec.ts's module doc): its call answered with
// what it printed so far, it runs on as its agent's background task (task_started, kind "program"), lighthouse_output
// reads it meanwhile, its end told its agent as the lighthouse app's note (`after.told`: never one it stopped itself);
// LIMITS.answered of an agent's at once; the registry of those running on, and the restart sweep that ends a previous
// run's -- this platform's alone, never another's on the same home; and running.ts's `afterAnswer`: no note to an
// agent closed. Each program runs as exec.test.ts's do, as a job of a real supervisor: skipped, saying why, where this
// machine can make no sandbox.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import {
  EXEC_ENDED,
  FROM_PROGRAMS,
  PROGRAM_ENDED,
  PROGRAM_SAID,
  programRecords,
  Programs,
  TASK_ENDED,
  TASK_STARTED,
  type AfterAnswer,
  type Caller,
  type ProgramTool,
  type Recorder,
} from "../src/agents/exec.ts";
import { afterAnswer } from "../src/agents/running.ts";
import { Sandboxes } from "../src/agents/sandbox.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { parts, text } from "./agent_tools_parts.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-answer-");
after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `not run: no sandbox here: ${made.why}` : false; // (selection/runners.py's NOT_RUN)

const said = (t: string, isError = false): ToolResult => ({ content: [{ type: "text", text: t }], isError });
const TOOLS: ProgramTool[] = [];
const call: Caller = async () => said("Shown.");

/** A recorder keeping each record, and an `after` keeping each note told (its `told` answering `answer`). */
function watching(answer = true) {
  const records: [string, Record<string, unknown>][] = [];
  const recorder: Recorder = { record: (kind, payload) => void records.push([kind, payload]), flush: async () => {} };
  const notes: [string, Record<string, unknown>][] = [];
  const wakes: boolean[] = [];
  let told: () => void = () => {};
  const toldOnce = new Promise<void>((r) => (told = r));
  const afterAnswer: AfterAnswer = {
    group: "g",
    channel: "c1",
    told: async (t, s, wake) => {
      notes.push([t, s]);
      wakes.push(wake);
      if ((s as { kind?: unknown }).kind === PROGRAM_ENDED) told(); // (its end)
      return answer;
    },
  };
  return { records, recorder, notes, wakes, toldOnce, afterAnswer };
}
const kinds = (records: [string, Record<string, unknown>][]) => records.map(([k]) => k);
const until = async (test: () => boolean, ms = 15_000) => {
  const end = Date.now() + ms;
  while (!test() && Date.now() < end) await new Promise((r) => setTimeout(r, 50));
  assert.ok(test(), "not in time");
};

describe("exec.ts: records for live Chat", () => {
  it("publishes the resolved Codex description before the first command and uses one run ID", { skip }, async () => {
    const events: [string, Record<string, unknown>][] = [];
    let published = 0;
    const recorder: Recorder = {
      chat: true,
      record: (kind: string, payload: Record<string, unknown>) => void events.push([kind, payload]),
      flush: async () => {
        published = events.length;
      },
    };
    const code = "lighthouse.machine.run('pwd')\nprint('done')";
    await new Programs({ jobs }).run(
      "c1",
      { code, description: "Read the directory" },
      [
        {
          name: "executor_run",
          description: "Run a command",
          inputSchema: { type: "object", required: ["command"], properties: { command: { type: "string" } } },
          kind: "machine",
          tool: "run",
        },
      ],
      async (name, args) => {
        assert.equal(published, 1);
        assert.equal(name, "executor_run");
        assert.equal(args.call, String(events[0][1].run) + ":1");
        return said('{"output":"/w","code":0}');
      },
      undefined,
      recorder,
    );
    assert.deepEqual(
      events.map(([kind]) => kind),
      ["exec_started", "exec_call", "exec_ended"],
    );
    const run = events[0][1].run;
    assert.deepEqual(events[0][1], { run, code, description: "Read the directory" });
    assert.equal(events[1][1].run, run);
    assert.equal(events[2][1].run, run);
    assert.equal(events[2][1].ok, true);
    assert.equal(published, 3);
  });
});

describe("exec.ts: lighthouse.answer_now, a program that runs on", () => {
  it(
    "answers its call with what it printed so far; runs on as a task; its end, with what it printed after, told",
    { skip },
    async () => {
      const w = watching();
      const programs = new Programs({ jobs });
      const code = [
        "import time",
        "print('first')",
        "got = lighthouse.answer_now()",
        "print('answered', got['answered'], lighthouse.answer_now()['answered'])",
        "time.sleep(0.5)",
        "print('last')",
        "raise SystemExit(3)",
      ].join("\n");
      const got = await programs.run(
        "a1",
        { code, description: "Count things" },
        TOOLS,
        call,
        undefined,
        w.recorder,
        w.afterAnswer,
      );
      assert.equal(got.isError, false);
      const id = programs.running("a1")[0]?.id ?? "";
      assert.match(
        text(got),
        new RegExp(`^first\\n\\(program ${id} runs on as your background task, to its time limit`),
      );
      assert.equal(programs.running("a1")[0].answered, true);
      // written before the answer went back: its run (paired with this answer), and its task
      assert.deepEqual(kinds(w.records), [EXEC_ENDED, TASK_STARTED]);
      assert.equal(w.records[0][1].answered, true);
      assert.equal(typeof w.records[0][1].code_sha256, "string");
      assert.deepEqual(
        [w.records[1][1].task, w.records[1][1].kind, w.records[1][1].label, w.records[1][1].platform_run],
        [id, "program", "Count things", programs.runId],
      );
      // lighthouse_output reads it meanwhile
      const read = await programs.output("a1", id, 0, 10);
      assert.ok(String(read?.output).startsWith("first\n"));
      assert.equal(await programs.output("someone else", id), null); // (another agent's: none)
      await w.toldOnce;
      // its end: recorded (no code_sha256: its answer was paired already), its task over, it told
      assert.deepEqual(kinds(w.records), [EXEC_ENDED, TASK_STARTED, EXEC_ENDED, TASK_ENDED]);
      assert.deepEqual(
        [w.records[2][1].answered, w.records[2][1].exit, "code_sha256" in w.records[2][1]],
        ["ended", 3, false],
      );
      const [note, what] = w.notes[0];
      assert.ok(note.startsWith(`${FROM_PROGRAMS}Program ${id} "Count things" failed (exit code 3 after `), note);
      assert.ok(note.includes("What it printed since it answered:\nanswered True already\nlast\n"), note);
      assert.deepEqual([what.kind, (what.fields as Record<string, unknown>).how], [PROGRAM_ENDED, "Failed"]);
      // read for a while after its end: all of it, and how it ended
      const late = await programs.output("a1", id);
      assert.deepEqual([late?.running, late?.ended], [false, "exit code 3"]);
      assert.ok(String(late?.output).endsWith("last\n"));
    },
  );

  it(
    "is stopped by lighthouse_kill, not by Esc on the call it answered; one stopped so is told no one",
    { skip },
    async () => {
      const w = watching();
      const programs = new Programs({ jobs });
      const esc = new AbortController();
      const code = "import time\nlighthouse.answer_now()\ntime.sleep(60)";
      const got = await programs.run("a1", { code }, TOOLS, call, esc.signal, w.recorder, w.afterAnswer);
      assert.equal(got.isError, false);
      esc.abort(); // (its call's Esc, after it answered: nothing)
      await new Promise((r) => setTimeout(r, 300));
      const id = programs.running("a1")[0].id;
      assert.equal(await programs.kill("a1", id), true);
      await until(() => kinds(w.records).includes(TASK_ENDED));
      assert.equal(w.records.find(([k, p]) => k === EXEC_ENDED && p.answered === "ended")?.[1].stopped, "killed");
      assert.deepEqual(w.notes, []);
    },
  );

  it("refuses an answer past LIMITS.answered of the agent's running on at once, saying why", { skip }, async () => {
    const programs = new Programs({ jobs, limits: { answered: 1 } });
    const first = watching();
    await programs.run(
      "a1",
      { code: "import time\nlighthouse.answer_now()\ntime.sleep(60)" },
      TOOLS,
      call,
      undefined,
      first.recorder,
      first.afterAnswer,
    );
    const code = "try:\n    lighthouse.answer_now()\nexcept lighthouse.ToolError as e:\n    print(e)";
    const second = await programs.run("a1", { code }, TOOLS, call);
    assert.equal(
      text(second).trim(),
      "lighthouse.answer_now: 1 of your programs already run on after answering -- wait for one to end, or stop one " +
        "with lighthouse_kill; lighthouse_running lists them",
    );
    const other = await programs.run("a2", { code }, TOOLS, call, undefined, undefined, watching().afterAnswer); // (another agent's: its own)
    assert.match(text(other), /runs on as your background task/);
    for (const agent of ["a1", "a2"]) for (const p of programs.running(agent)) await programs.kill(agent, p.id);
  });

  it("keeps those running on in its registry, and its sweep ends a previous run's alone", { skip }, async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-answer-"));
    after(() => fs.rmSync(dir, { recursive: true, force: true }));
    const registry = path.join(dir, "run", "programs.json");
    const programs = new Programs({ jobs, registry, platform: "/home/one" });
    const w = watching();
    await programs.run(
      "a1",
      { code: "import time\nlighthouse.answer_now()\ntime.sleep(60)", description: "Long" },
      TOOLS,
      call,
      undefined,
      w.recorder,
      w.afterAnswer,
    );
    const listed = () =>
      (JSON.parse(fs.readFileSync(registry, "utf8")) as { programs: Record<string, unknown>[] }).programs;
    const id = programs.running("a1")[0].id;
    assert.deepEqual(
      listed().map((e) => [e.run, e.platform, e.platform_run, e.group, e.channel, e.description]),
      [[id, "/home/one", programs.runId, "g", "c1", "Long"]],
    );
    // a previous run's of this platform, and another platform's (the same home: the home split's), beside it
    const kept = listed();
    fs.writeFileSync(
      registry,
      JSON.stringify({
        programs: [
          ...kept,
          { ...kept[0], run: "old", platform_run: "before", channel: "c2", description: "Cut off" },
          { ...kept[0], run: "theirs", platform: "/home/two", platform_run: "x", channel: "c3" },
        ],
      }),
    );
    const records: [string, string, Record<string, unknown>][] = [];
    const told: [string, string][] = [];
    const n = await programs.sweep(
      (_g, channel, kind, payload) => void records.push([channel, kind, payload]),
      async (_g, channel, t) => (told.push([channel, t]), true),
    );
    assert.equal(n, 1);
    assert.deepEqual(
      records.map(([c, k, p]) => [c, k, p.run ?? p.task, p.stopped ?? null]),
      [
        ["c2", EXEC_ENDED, "old", "restarted"],
        ["c2", TASK_ENDED, "old", null],
      ],
    );
    assert.equal(told.length, 1);
    assert.ok(told[0][1].startsWith(`${FROM_PROGRAMS}Program old "Cut off" stopped (cut off: the platform restarted)`));
    assert.deepEqual(
      listed()
        .map((e) => e.run)
        .sort(),
      [id, "theirs"].sort(),
    ); // (this run's, and theirs, left)
    // and one that ends is out of it
    await programs.kill("a1", id);
    await until(() => !listed().some((e) => e.run === id));
    assert.deepEqual(
      listed().map((e) => e.run),
      ["theirs"],
    );
  });

  it(
    "notify: before it answered, a line of its answer; after, a note that wakes -- once a wakeEvery at most, those " +
      "within it held and told together; its limit held",
    { skip },
    async () => {
      const w = watching();
      const programs = new Programs({ jobs, limits: { notes: 4, wakeEvery: 800 } });
      const code = [
        "import time",
        "print(lighthouse.notify('before')['told'])",
        "lighthouse.answer_now()",
        "print(lighthouse.notify('one')['told'])",
        "print(lighthouse.notify('two')['told'], lighthouse.notify({'n': 3})['told'])",
        "time.sleep(2.5)", // (past the held ones' wake, 0.8 s after the first, and 0.8 s past it)
        "print(lighthouse.notify('four')['told'])",
        "try:",
        "    lighthouse.notify('five')",
        "except lighthouse.ToolError as e:",
        "    print(e)",
      ].join("\n");
      const got = await programs.run(
        "a1",
        { code, description: "Notes" },
        TOOLS,
        call,
        undefined,
        w.recorder,
        w.afterAnswer,
      );
      assert.ok(text(got).startsWith("before\nin its answer\n(program "), text(got));
      await w.toldOnce;
      await until(() => w.notes.some(([, s]) => s.kind === PROGRAM_ENDED));
      // one woke at once; two and three held, then told together as one wake; four woke once the time had passed
      const said = w.notes.map(([t, s], i) => [t.replace(/Program [0-9a-f-]+/, "Program P"), s.kind, w.wakes[i]]);
      assert.deepEqual(said.slice(0, 3), [
        [`${FROM_PROGRAMS}Program P "Notes", still running, says: one`, PROGRAM_SAID, true],
        [`${FROM_PROGRAMS}Program P "Notes", still running, says: two\n{'n': 3}`, PROGRAM_SAID, true],
        [`${FROM_PROGRAMS}Program P "Notes", still running, says: four`, PROGRAM_SAID, true],
      ]);
      assert.deepEqual([said[3][1], said[3][2]], [PROGRAM_ENDED, true]);
      assert.ok(
        w.notes[3][0].includes("True\nheld held\nTrue\nlighthouse.notify: a program tells you 4 times at most"),
        w.notes[3][0],
      );
    },
  );

  it("notify: one still held as the program ends goes with its end's, never a wake of its own", { skip }, async () => {
    const w = watching();
    const programs = new Programs({ jobs, limits: { wakeEvery: 60_000 } });
    const code = "lighthouse.answer_now()\nlighthouse.notify('first')\nlighthouse.notify('last words')";
    await programs.run("a1", { code }, TOOLS, call, undefined, w.recorder, w.afterAnswer);
    await w.toldOnce;
    await until(() => w.notes.some(([, s]) => s.kind === PROGRAM_ENDED));
    assert.deepEqual(
      w.notes.map(([t, s], i) => [t.split("says: ")[1] ?? s.kind, w.wakes[i]]),
      [
        ["first", true],
        ["last words", false],
        [PROGRAM_ENDED, true],
      ],
    );
  });

  it(
    "lighthouse_output reads 30,000 characters at most at a time (LIMITS.output), on from `next`",
    { skip },
    async () => {
      const programs = new Programs({ jobs, limits: { output: 10 } });
      const w = watching();
      await programs.run(
        "a1",
        { code: "import time\nprint('x' * 25)\nlighthouse.answer_now()\ntime.sleep(60)" },
        TOOLS,
        call,
        undefined,
        w.recorder,
        w.afterAnswer,
      );
      const id = programs.running("a1")[0].id;
      const first = await programs.output("a1", id);
      assert.deepEqual([first?.output, first?.next], ["x".repeat(10), 10]);
      const second = await programs.output("a1", id, 20);
      assert.deepEqual([second?.output, second?.next], ["xxxxx\n", 26]);
      await programs.kill("a1", id);
    },
  );

  it("says, never shows, an image shown after it answered", { skip }, async () => {
    const w = watching();
    const programs = new Programs({ jobs });
    const png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
    const code = `import base64\nlighthouse.show(base64.b64decode('${png}'))\nlighthouse.answer_now()\nlighthouse.show(base64.b64decode('${png}'))`;
    const got = await programs.run("a1", { code }, TOOLS, call, undefined, w.recorder, w.afterAnswer);
    assert.equal(got.content.filter((p) => (p as { type?: string }).type === "image").length, 1); // (the one before)
    await w.toldOnce;
    assert.ok(
      w.notes[0][0].includes("(lighthouse.show: an image not shown: the program had answered already"),
      w.notes[0][0],
    );
  });
});

describe("running.ts's afterAnswer (tools.ts's): an answered program's end told its agent", () => {
  it("as the lighthouse app's note, never to an agent closed -- recorded all the same", async () => {
    for (const [code, expected] of [
      ["idle", 1],
      ["closed", 0],
    ] as const) {
      const noted: string[] = [];
      const { p } = parts({ answers: (op) => (op === "agent_now" ? { code } : null) });
      const note = async (_g: string, channel: string, t: string, _s: unknown, wake?: boolean) =>
        void noted.push(`${channel}: ${t} (${wake})`);
      const told = await afterAnswer({ ...p, note }, "g", "c1").told("ended", {}, true);
      assert.equal(told, expected === 1);
      assert.deepEqual(noted, expected ? ["c1: ended (true)"] : []);
    }
  });
});

describe("exec.ts's programRecords: an answered program's notes, and the one that wakes", () => {
  it("writes lighthouse.notify's as notes its next call carries -- many, no wake -- and wakes for its end alone", async () => {
    const written: Record<string, unknown>[] = [];
    const woken: Record<string, unknown>[][] = [];
    const apps = {
      write: (_g: string, _p: Record<string, unknown>, events: Record<string, unknown>[]) =>
        void written.push(...events),
      flush: async () => {},
      notes: {
        woken: async (_n: string, _g: string, _c: string, events: Record<string, unknown>[]) => (
          woken.push(events),
          []
        ),
      },
    };
    const notes = programRecords(apps, () => 1);
    assert.equal("programsAt" in notes, false); // (no home: answered programs kept nowhere)
    assert.deepEqual(programRecords(apps, () => 1, "/h").programsAt, {
      registry: "/h/run/programs.json",
      platform: "/h",
    });
    for (const n of [1, 2, 3]) await notes.note("g", "c1", `said ${n}`, { kind: PROGRAM_SAID }, false);
    assert.equal(woken.length, 0); // (the agent idle: three notes held for its next call, no turn of their own)
    assert.deepEqual(
      written.map((e) => [
        e.type,
        (e.payload as Record<string, unknown>).text,
        (e.payload as Record<string, unknown>).stream,
      ]),
      [1, 2, 3].map((n) => ["context_stream", `said ${n}`, "Programs"]),
    );
    await notes.note("g", "c1", "ended", { kind: PROGRAM_ENDED });
    assert.equal(woken.length, 1); // (its end: the message that starts its next turn, which carries the three)
    assert.equal((woken[0][0].payload as Record<string, unknown>).text, "ended");
    assert.equal(written.length, 3);
  });
});

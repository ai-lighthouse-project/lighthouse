// When the closed turns' revision changes (@lighthouse/turns' indexed.ts, agent.ts's apply): Chat's panel keeps the
// earlier turns it read by this revision, so a new revision draws each of them loading and reads it again. Work in the
// latest turn -- its thinking and text, its calls and their results, model calls and their reads, a program's own rows,
// a new opening and the records of its send -- keeps the revision and what was read of the closed turns; what changes a
// closed turn -- an interrupted call's failure stored after the next prompt, a program's earlier row, a subagent's
// report, a scheduled prompt relabelling an opening -- makes a new one, and the view then matches a fresh replay.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { AgentView } from "@lighthouse/turns/agent";
import type { Event, Source } from "@lighthouse/turns/types";
import { AGENT, Log, T } from "./views.fixture.ts";

const text = (t: string) => [{ kind: "text", role: "assistant", text: t }] as Event["parts"];

function setup() {
  const log = new Log();
  log.user("First");
  log.add("agent_message", text("One"));
  const second = log.user("Second");
  log.add("agent_message", text("Partial two"));
  log.reads.push({ id: 1, at: T + 4, row: second.row }); // (the call that wrote it: read with the opening)
  const source: Source = { events: async (ask) => ({ ...log.page(ask), source: "same" }), body: async () => null };
  return { log, source, second };
}

/** The view of `v` (each closed turn read as Chat's panel reads it: `readIndexed`) -- equal to a fresh replay's. */
async function sameAsReplay(v: AgentView, source: Source) {
  const total = v.turns().length;
  for (let n = 0; n < total - 1; n++) await v.readIndexed(source, n);
  const ask = { at: T + 100, now: null, from: 0, to: total };
  const replay = new AgentView(AGENT);
  await replay.readAll(source);
  const got = v.view(ask);
  assert.deepEqual(got.turns, replay.view(ask).turns);
  return got.turns as { text: string; stopped: unknown; replies: { text?: string }[] }[];
}

describe("the closed turns' history revision", () => {
  it("is kept as the latest turn works, a new turn opens and its send is recorded", async () => {
    const { log, source, second } = setup();
    const v = new AgentView(AGENT);
    await v.drawn(source);
    await sameAsReplay(v, source);
    const revision = v.historyRevision;
    const asked = log.asked.length;
    const live = async (what: string, add: () => void) => {
      add();
      await v.catchUp(source);
      assert.equal(v.historyRevision, revision, what);
    };
    await live("thinking", () => log.add("agent_reasoning", [{ kind: "thinking", role: "assistant", text: "Hm" }]));
    await live("a model call and its read", () => {
      log.add("model_call");
      log.reads.push({ id: 2, at: T + 8, row: log.events.length });
    });
    const call = log.add("tool_call", [
      { kind: "call", name: "Bash", id: "run1", input: { command: "ls" }, view: { shape: "shell", command: "ls" } },
    ] as Event["parts"]);
    await v.catchUp(source);
    assert.equal(v.historyRevision, revision, "a call");
    await live("its result", () =>
      log.add("tool_output", [{ kind: "result", role: "tool", id: "run1", text: "a.py" }] as Event["parts"]),
    );
    await live("a program's own rows", () =>
      log.add("exec_ended", [], { properties: { program_rows: [call.row] }, payload: { run: "p1" } }),
    );
    await live("records the view reads none of", () => {
      log.add("file_touched");
      log.add("task_activity");
      log.add("reply_part", [], { payload: { type: "text", text: "Two" } });
    });
    await live("a new turn and its send", () => {
      log.add("chat_sent", [], { payload: { text: "Third", at: T + 20, cid: "s1" } });
      log.user("Third");
      log.add("delivered", [], { payload: { text: "Third", at: T + 21, cid: "s1" } });
      log.add("chat_stored", [], { payload: { cid: "s1" } });
    });
    await live("the new turn's answer", () => log.add("agent_message", text("Three")));
    const turns = await sameAsReplay(v, source);
    assert.deepEqual(
      turns.map((t) => t.text),
      ["First", "Second", "Third"],
    );
    // the turn closed before the work began (its events read up to the next opening, Second's row) not read again
    assert.deepEqual(
      log.asked.slice(asked).filter((a) => a.before === second.row && a.after !== undefined && !a.types),
      [],
    );
  });

  it("is new once a call's failure stored after the next prompt stops a closed turn, as a replay has it", async () => {
    const { log, source } = setup();
    const v = new AgentView(AGENT);
    await v.drawn(source);
    log.user("Third");
    await v.catchUp(source);
    const revision = v.historyRevision;
    assert.equal((await sameAsReplay(v, source))[1].stopped, null);
    log.add("call_failed", [], {
      properties: { read_id: 1 },
      payload: { status: 499, reached: "text", withdrawn: false },
    });
    await v.catchUp(source);
    assert.notEqual(v.historyRevision, revision);
    assert.match(JSON.stringify((await sameAsReplay(v, source))[1].stopped), /interrupted/);
  });

  for (const [what, add] of [
    [
      "a program changing a closed turn's row",
      (log: Log) => log.add("exec_ended", [], { properties: { program_rows: [2] }, payload: { run: "p0" } }),
    ],
    [
      "a subagent's report",
      (log: Log) =>
        log.add("tool_output", [
          { kind: "text", role: "tool", text: "Done.", said: { kind: "agent_report" } },
        ] as unknown as Event["parts"]),
    ],
    [
      "a scheduled prompt's firing relabelling the latest opening",
      (log: Log) =>
        log.add("delivered", [], {
          payload: {
            text: "Third",
            at: T + log.events.findLast((e) => e.type === "user_message")!.row,
            sender: {
              from: "schedule",
              id: "w1",
              name: null,
              text: "Third",
            },
          },
        }),
    ],
  ] as const)
    it("is new with " + what + ", as a replay has it", async () => {
      const { log, source } = setup();
      const v = new AgentView(AGENT);
      await v.drawn(source);
      log.user("Third");
      await v.catchUp(source);
      await sameAsReplay(v, source);
      const revision = v.historyRevision;
      add(log);
      await v.catchUp(source);
      assert.notEqual(v.historyRevision, revision);
      const turns = await sameAsReplay(v, source);
      if (what.startsWith("a scheduled"))
        assert.deepEqual(
          turns.map((t) => t.text),
          ["First", "Second"],
        ); // (joined)
    });
});

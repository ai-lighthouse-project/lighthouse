// An agent's message its answer ended with (heads.ts's `ends_turn`): its reply then, known by what came after it -- no
// call of that answer -- whatever its harness, since a model ends its turn with an answer that calls no tool. Chat keeps
// it open (laid.ts) though a message not the user's (another agent's, a notice, a watch's news) started the agent
// working again in the same turn; a message a call said (chat_say's), a script's or a program's, never.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { answerGoesOn } from "./ends.ts";
import { pass, type Ev } from "./heads.ts";
import type { Part, Sender } from "./types.ts";

const ev = (row: number, type: string, parts: Part[]): Ev => ({ row, type, at: row, parts, stored: null });
const user = (text: string, sender?: Sender): Part =>
  ({ kind: "text", role: "user", text, ...(sender ? { sender } : {}) }) as Part;
const reply = (text: string): Part => ({ kind: "text", role: "assistant", text }) as Part;
const call = (id: string, name = "Bash"): Part => ({ kind: "call", id, name, input: { command: "ls" } }) as Part;
const result = (id: string): Part => ({ kind: "result", id, text: "ok" }) as Part;
const thought = (text: string): Part => ({ kind: "thinking", text }) as Part;
/** A chat_say call, as knowledge's parts.py gives it: a text of the agent's, of the call's id, with its type. */
const say = (id: string, text: string): Part =>
  ({ kind: "text", role: "assistant", id, text, message_type: "progress_update" }) as Part;
const actor: Sender = { from: "actor", id: "a-1", name: "A", text: "(1) is done: abc123." };

const ctx = { stops: [], held: [], reports: {}, sent: [] };
/** Each turn's messages: [its words, whether it ends an answer]. */
const ends = (evs: Ev[]) =>
  pass(ctx, evs, null, true).turns.map((t) =>
    (t.replies as { kind: string; text?: string; ends_turn?: boolean }[])
      .filter((r) => r.kind === "text")
      .map((r) => [r.text, r.ends_turn === true]),
  );

describe("a message an answer of the agent's ended with", () => {
  it("is marked where what came next is no call of its answer, the turn going on after another's message", () => {
    const evs = [
      ev(1, "user_message", [user("Run (1) and (2).")]),
      ev(2, "agent_message", [reply("Starting both.")]),
      ev(3, "tool_call", [call("c1")]),
      ev(4, "tool_output", [result("c1")]),
      ev(5, "agent_message", [reply("Both started; I'll report when they're done.")]),
      ev(6, "user_message", [user("wrapped", actor)]), // (another's message: a row of the turn, it working again)
      ev(7, "agent_reasoning", [thought("Now (2).")]),
      ev(8, "agent_message", [reply("(1) is done as abc123.")]),
      ev(9, "tool_call", [say("c2", "Pushing (2).")]), // (chat_say: a call of the answer, which went on)
      ev(10, "tool_call", [call("c3")]),
      ev(11, "tool_output", [result("c2"), result("c3")]),
      ev(12, "agent_message", [reply("Both done.")]), // (the latest: nothing after it yet)
    ];
    assert.deepEqual(ends(evs), [
      [
        ["Starting both.", false],
        ["Both started; I'll report when they're done.", true],
        ["(1) is done as abc123.", false],
        ["Pushing (2).", false],
        ["Both done.", false],
      ],
    ]);
  });

  it("is not marked as its turn's last, the user's next turn after it; a thought before its call leaves it unmarked", () => {
    const evs = [
      ev(1, "user_message", [user("a")]),
      ev(2, "agent_message", [reply("Looking.")]),
      ev(3, "agent_reasoning", [thought("so")]),
      ev(4, "tool_call", [call("c1")]),
      ev(5, "tool_output", [result("c1")]),
      ev(6, "agent_message", [reply("Here it is.")]),
      ev(7, "user_message", [user("b")]),
      ev(8, "agent_message", [reply("And b.")]),
    ];
    assert.deepEqual(ends(evs), [
      [
        ["Looking.", false],
        ["Here it is.", false],
      ],
      [["And b.", false]],
    ]);
  });

  it("is never a message a program or a script said, given with its call's result", () => {
    const program: Part = {
      kind: "text",
      role: "assistant",
      text: "Found 3.",
      message_type: "progress_update",
    } as Part;
    const evs = [
      ev(1, "user_message", [user("Count them.")]),
      ev(2, "tool_call", [call("p1", "mcp__ag-apps__lighthouse_exec")]),
      ev(3, "tool_output", [program, result("p1")]),
      ev(4, "user_message", [user("wrapped", actor)]),
      ev(5, "agent_message", [reply("Done.")]),
    ];
    assert.deepEqual(ends(evs), [
      [
        ["Found 3.", false],
        ["Done.", false],
      ],
    ]);
  });

  it("is told by the part after it: a call or a result, it went on; a thought or no words, nothing; else ended", () => {
    assert.equal(answerGoesOn(call("c")), true);
    assert.equal(answerGoesOn(result("c")), true);
    assert.equal(answerGoesOn(say("c", "x")), true);
    assert.equal(answerGoesOn(thought("t")), null);
    assert.equal(answerGoesOn(reply("  ")), null);
    assert.equal(answerGoesOn(user("next")), false);
    assert.equal(answerGoesOn(user("wrapped", actor)), false);
    assert.equal(answerGoesOn(reply("another")), false);
    assert.equal(answerGoesOn({ kind: "note", name: "context" } as Part), false);
  });
});

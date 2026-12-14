// agents/ (step 15.6), its own rules, the part agents.test.ts has no room for: what agents.state says an agent asks and why it fails (the Python server's calls.py's `_asking`, `_failing`).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { asking, failing, stateOf } from "../src/agents/calls.ts";

type Row = Record<string, unknown>;

describe("what agents.state says", () => {
  it("of what an agent asks: a dialog, a permission, a plan, a question with its options, cut to its words", () => {
    assert.equal(asking(null), null);
    assert.deepEqual(asking({ kind: "dialog", id: 7, menu: true, title: "Pick", options: ["a", { label: "b" }] }), {
      id: "7",
      kind: "menu",
      text: "Pick",
      options: [
        { id: "0", label: "a" },
        { id: "1", label: "b" },
      ],
    });
    assert.equal(asking({ kind: "dialog", said: "Allow?" })?.kind, "permission");
    assert.deepEqual(asking({ kind: "permission", id: "p", tool: "Bash" }), {
      id: "p",
      kind: "permission",
      text: "Bash",
      options: [],
    });
    assert.equal(asking({ kind: "plan", plan: "Do it" })?.text, "Do it");
    const long = "é".repeat(2001);
    const q = asking({
      kind: "weird",
      questions: [{ question: long, options: Array.from({ length: 25 }, (_, n) => ({ label: `o${n}` })) }],
    }) as Row;
    assert.equal(q.kind, "question");
    assert.equal(q.text, `${"é".repeat(2000)}…`);
    assert.equal((q.options as unknown[]).length, 20);
  });

  it("of its calls failing: while at work, or its error's; none while idle", () => {
    assert.deepEqual(failing("running", { error: "429" }, null), { error: "429", retry_at: null });
    assert.equal(failing("idle", { error: "429" }, null), null);
    assert.deepEqual(failing("error", { error: "calls" }, { error: "stopped by it" }), {
      error: "stopped by it",
      retry_at: null,
    });
    assert.deepEqual(failing("error", null, null), { error: "", retry_at: null });
  });

  it("of its state: its turn over unless it starts or runs, how it was cut off", () => {
    assert.deepEqual(stateOf({ code: "running", asking: null, failing: null, stop: null, cut_off: null }), {
      status: "running",
      turn_over: false,
      asking: null,
      failing: null,
      stopped: null,
    });
    assert.equal(stateOf({ code: "idle", cut_off: "esc" }).stopped, "esc");
    assert.equal(stateOf({ code: "starting" }).turn_over, false);
  });
});

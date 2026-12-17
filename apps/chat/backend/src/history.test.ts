// The History view's layout as Chat's backend makes it (history/: DESIGN.md "Step 19b", phase 3b): text as Python wrote
// it (py.ts), the transcript (render.ts) -- its parts cut in the middle, its fences, its sessions, tasks and turns --
// and the routes' work (history.ts) of the system tier's general reads, faked: the outline, a search's snippets, an
// export, a model run and the prompt it is given, too much history refused. (Of a real database, through the agent
// layer's reads, as the platform answers them: tests/test_platform_history.py.)
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { Invalid, Refused } from "@lighthouse/app";
import type { JSONObject } from "@lighthouse/app/system";
import { complete, exported, outline, search, type Agents, type Jobs } from "./history/history.ts";
import { dumps, length, slice, str, strip, thousands, truthy, words } from "./history/py.ts";
import { CLIP, cut, fenced, part, render, type Picked } from "./history/render.ts";

describe("text as Python writes it", () => {
  it("counts and slices by code points", () => {
    assert.equal(length("a😀b"), 3);
    assert.equal(slice("a😀bc", 1, 3), "😀b");
    assert.equal(slice("abc", 1), "bc");
    assert.equal(length("\ud83d"), 1); // a lone surrogate: one
  });

  it("knows Python's whitespace, and its thousands, truth and f-strings", () => {
    assert.equal(words("  a\u001c b\u0085c﻿d  "), "a b c﻿d"); // (\x1c and \x85 are; U+FEFF is not)
    assert.equal(strip("　x\t"), "x");
    assert.equal(thousands(1234567), "1,234,567");
    assert.equal(thousands(12), "12");
    assert.deepEqual([truthy([]), truthy({}), truthy(0), truthy("x"), truthy([0])], [false, false, false, true, true]);
    assert.deepEqual([str(null), str(true), str(1.5), str("x")], ["None", "True", "1.5", "x"]);
  });

  it("writes JSON as json.dumps(ensure_ascii=False, indent=1)", () => {
    assert.equal(
      dumps({ a: [1, { b: "é\n\u0001" }], c: {}, d: [] }),
      '{\n "a": [\n  1,\n  {\n   "b": "é\\n\\u0001"\n  }\n ],\n "c": {},\n "d": []\n}',
    );
    assert.deepEqual(
      [dumps(null), dumps(undefined), dumps(1e-5), dumps(0.25), dumps(2 ** 60)],
      ["null", "null", "1e-05", "0.25", "1152921504606846976"],
    );
  });
});

describe("the transcript", () => {
  it("cuts long parts in the middle, and fences past any backticks", () => {
    const c = cut("a".repeat(50) + "b".repeat(50), 20);
    assert.ok(c.startsWith("a".repeat(15)) && c.endsWith("b".repeat(5)));
    assert.match(c, /80 characters left out/);
    assert.equal(cut("short", null), "short");
    assert.equal(cut("x", 0), "");
    assert.equal(fenced("a ``` b"), "````\na ``` b\n````");
  });

  it("draws each part as the model reads it", () => {
    assert.equal(
      part({ kind: "call", name: "", input: { path: "/x" } }, CLIP),
      '**Tool call** `tool`:\n\n```\n{\n "path": "/x"\n}\n```',
    );
    assert.equal(part({ kind: "result", text: " ", error: true }, CLIP), "**Tool output (error):**\n\n(none)");
    assert.equal(part({ kind: "thinking", text: "" }, CLIP), "");
    assert.equal(part({ kind: "note", name: null, text: "a\nb" }, CLIP), "> [system] a\n> b");
    assert.equal(part({ kind: "text", role: "system", text: "s" }, CLIP), "> [system] s");
  });

  it("puts each agent's events together, under its tasks and turns", () => {
    const picked: Picked = {
      rows: [[1, 4]],
      events: [
        {
          row_id: 1,
          channel: "c1",
          type: "user_message",
          tokens: 2,
          at: 0,
          parts: [{ kind: "text", role: "user", text: "go" }],
        },
        {
          row_id: 2,
          channel: "c2",
          type: "user_message",
          tokens: null,
          at: 1800000000,
          parts: [{ kind: "text", role: "user", text: "hi" }],
        },
        {
          row_id: 3,
          channel: "c1",
          type: "agent_message",
          tokens: 3,
          at: 5,
          parts: [{ kind: "text", role: "assistant", text: "done" }],
        },
      ],
      agents: { c1: { cwd: "/w", user_messages: [1] }, c2: { cwd: null, user_messages: [2] } },
    };
    const tasks = {
      c1: [{ channel: "c1", index: 0, name: "Go", description: "", first_row: 1, last_row: 1, tokens: 1 }],
    };
    const { text, about } = render(picked, tasks, null);
    assert.equal(
      text,
      "# Session c1 (in /w)\n\n## Task 1: Go\n\n### Turn 1\n\n**User:**\n\ngo\n\n**Assistant:**\n\ndone\n\n" +
        "# Session c2\n\n### Turn 1 (2027-01-15 08:00 UTC)\n\n**User:**\n\nhi\n",
    );
    assert.deepEqual(about, { messages: 3, turns: 2, channels: ["c1", "c2"], dirs: ["/w"], tokens: 5 });
  });
});

/** The system tier's reads faked: `answers` by call, each fn(args) -> its answer; every call kept in `asked`. */
function faked(answers: Record<string, (args: Record<string, unknown>) => unknown>) {
  const asked: [string, Record<string, unknown>][] = [];
  const ask = (call: string, args: Record<string, unknown>) => {
    asked.push([call, args]);
    return Promise.resolve(answers[call](args) as JSONObject);
  };
  const agents: Agents = {
    groupEvents: (o = {}) => ask("group_events", o),
    tasks: (o = {}) => ask("tasks", o),
    find: (q, o = {}) => ask("find", { q, ...o }),
    pickedEvents: (rows, o = {}) => ask("picked_events", { rows, ...o }),
    storedEvents: (rows, o = {}) => ask("stored_events", { rows, ...o }),
  };
  const jobs: Jobs = { complete: (prompt, instruction, o = {}) => ask("complete", { prompt, instruction, ...o }) };
  return { agents, jobs, asked };
}

const PICKED = (n: number, size: number): Picked => ({
  rows: [[1, n]],
  events: Array.from({ length: n }, (_, i) => ({
    row_id: i + 1,
    channel: "c1",
    type: "agent_message",
    tokens: 1,
    at: null,
    parts: [{ kind: "text", role: "assistant", text: "x".repeat(size) }],
  })),
  agents: { c1: { cwd: null, user_messages: [] } },
});

describe("the routes' work", () => {
  it("makes the outline of the group's events and what ag made of them, or says why not", async () => {
    const f = faked({
      group_events: () => ({ events: [{ row_id: 1 }], more: true }),
      tasks: () => ({ tasks: [{ name: "T" }], builds: { c1: { since: 1 } } }),
    });
    assert.deepEqual(await outline(f.agents, "g", "c1", 4), {
      events: [{ row_id: 1 }],
      tasks: [{ name: "T" }],
      builds: { c1: { since: 1 } },
      more: true,
    });
    assert.deepEqual(f.asked, [
      ["group_events", { group: "g", channel: "c1", after: 4, limit: 5000, preview: 300 }],
      ["tasks", { group: "g", channel: "c1" }],
    ]);
    const none = faked({ group_events: () => ({ error: "no database" }), tasks: () => ({ tasks: [], builds: {} }) });
    assert.deepEqual(await outline(none.agents, "g", null, 0), { error: "no database" });
  });

  it("makes a search's snippets of the words around each match", async () => {
    const f = faked({
      find: () => ({ hits: [{ row_id: 3, text: 'a\\nb  "c"\n d', before: true, after: false }], more: false }),
    });
    assert.deepEqual(await search(f.agents, "g", null, "b"), {
      hits: [{ row_id: 3, snippet: '…a b "c" d' }],
      more: false,
    });
    assert.deepEqual(f.asked, [["find", { q: "b", group: "g", around: 90, limit: 2000 }]]);
  });

  it("exports the transcript whole, or the events as stored", async () => {
    const now = new Date(2026, 10, 29, 9, 5);
    const f = faked({
      picked_events: () => PICKED(1, 20_000),
      tasks: () => ({ tasks: [], builds: {} }),
      stored_events: () => ({ events: [{ row_id: 1, payload: { a: 1 } }] }),
    });
    const md = await exported(f.agents, "g", [1], "md", now);
    assert.equal(md.name, "history-g-20261129-0905.md");
    assert.ok(md.text.includes("x".repeat(20_000))); // whole
    const js = await exported(f.agents, "g", [1], "json", now);
    assert.equal(
      js.text,
      '{\n "gatherer": "g",\n "events": [\n  {\n   "row_id": 1,\n   "payload": {\n    "a": 1\n   }\n  }\n ]\n}',
    );
    await assert.rejects(exported(f.agents, "g", [1], "pdf", now), Invalid);
  });

  it("gives the model the transcript, clipped -- tightly where it is long -- and refuses too much", async () => {
    const f = faked({
      picked_events: () => PICKED(60, 10_000),
      tasks: () => ({ tasks: [], builds: {} }),
      complete: (a) => ({ id: "j1", prompt_tokens: Math.floor(length(String(a.prompt)) / 4), running: true }),
    });
    const job = await complete(f.agents, f.jobs, "g", [[1, 60]], "Sum it up.", "Briefly.", "platform-summary");
    assert.deepEqual(
      { ...job, prompt_tokens: undefined },
      {
        id: "j1",
        gatherer: "g",
        purpose: "platform-summary",
        rows: [[1, 60]],
        messages: 60,
        turns: 1,
        channels: ["c1"],
        dirs: [],
        tokens: 60,
        prompt_tokens: undefined,
        running: true,
        model: undefined,
        output: undefined,
        error: undefined,
        finished: undefined,
      },
    );
    const [, asked] = f.asked.find(([call]) => call === "complete")!;
    assert.deepEqual(
      [asked.instruction, asked.purpose, asked.group, asked.channel],
      ["Sum it up.", "platform-summary", "g", "c1"],
    );
    const prompt = String(asked.prompt);
    assert.ok(prompt.startsWith("Briefly.\n\n# The history\n\n# Session c1\n\n### Before the first message"));
    assert.ok(length(prompt) <= 500_000 && length(prompt) > 300_000); // 600,000 of words, each cut to 6,000 (TIGHT)
    const big = faked({
      picked_events: () => PICKED(90, 10_000),
      tasks: () => ({ tasks: [], builds: {} }),
      complete: () => ({}),
    });
    await assert.rejects(complete(big.agents, big.jobs, "g", [[1, 90]], "Sum it up.", "", "x"), (e: Error) => {
      assert.ok(e instanceof Refused);
      assert.match(
        e.message,
        /^too much history for one call: about [\d,]+ tokens with tool output shortened, over the 125,000 limit\. Pick less\.$/,
      );
      return true;
    });
  });
});

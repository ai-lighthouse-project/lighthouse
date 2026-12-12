import assert from "node:assert/strict";
import { it } from "node:test";
import { summarized } from "./window.ts";

it("sends the same summary regardless of reply, follow-up, output and artifact size", () => {
  const header = { n: 2, row_id: 5, at: 10, kind: "user", text: "Earlier question", calls: 3 };
  const summary = (text: string) =>
    summarized({
      turns_from: 2,
      turns_count: 8,
      source: "fixture",
      history_revision: "one",
      turns: [
        {
          ...header,
          more: [{ text }],
          output: text,
          artifacts: [{ title: text }],
          replies: [{ text }],
          stopped: { text },
          work: { last: text },
        },
      ],
    });
  const small = summary("x");
  assert.deepEqual(JSON.parse(JSON.stringify(small)), {
    turns_from: 2,
    turns_count: 8,
    source: "fixture",
    history_revision: "one",
    turns: [{ ...header, bare: true, replied: true, replies: [] }],
  });
  assert.deepEqual(summary("x".repeat(100_000)), small);
});

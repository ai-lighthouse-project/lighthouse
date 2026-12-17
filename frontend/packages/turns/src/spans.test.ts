// (step 36's 2b) A page's texts sent once put back (spans.ts): each where it was, from its event's longest -- counted in
// UTF-16 code units, as the agent layer counts them -- and a span that cannot be put back fails, with its event's row.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { restored, SpanError } from "./spans.ts";
import type { Page } from "./types.ts";

const words =
  'Message from actor 79f0 \u{1F600} (answer it with: lighthouse actors send 79f0 "..."): the report is in.';

function page(): Page {
  const said = words.slice(words.indexOf("the report"));
  return {
    events: [
      {
        row: 7,
        type: "user_message",
        at: 1,
        agent: "a",
        text: null,
        payload: null,
        properties: { words: "" },
        parts: [{ kind: "text", role: "user", text: `<pasted>${words}</pasted>`, sender: { from: "actor", text: "" } }],
        cut: [],
      },
    ],
    first: 1,
    next: 7,
    more: false,
    newest: 7,
    remade: false,
    withdrawn: [],
    reads: [],
    reads_next: 0,
    reads_more: false,
    spans: [
      { row: 7, path: ["properties", "words"], within: ["parts", 0, "text"], start: 8, end: 8 + words.length },
      {
        row: 7,
        path: ["parts", 0, "sender", "text"],
        within: ["parts", 0, "text"],
        start: 8 + words.indexOf(said),
        end: 8 + words.length,
      },
    ],
  } as unknown as Page;
}

describe("a page's texts sent once", () => {
  it("are put back where they were, a character past the BMP counted as JavaScript does", () => {
    const got = restored(page());
    const e = got.events[0] as unknown as { properties: { words: string }; parts: { sender: { text: string } }[] };
    assert.equal(e.properties.words, words);
    assert.equal(e.parts[0].sender.text, "the report is in.");
    assert.deepEqual(got.spans, []);
  });

  it("fail the read where one cannot be put back, never an empty text", () => {
    const bad = (change: (p: Page) => void, why: RegExp) => {
      const p = page();
      change(p);
      assert.throws(
        () => restored(p),
        (err: Error) => err instanceof SpanError && /^event 7: /.test(err.message) && why.test(err.message),
      );
    };
    bad((p) => (p.spans[0].start = -1), /not in its/);
    bad((p) => (p.spans[0].end = 10_000), /not in its/);
    bad((p) => (p.spans[0].within = ["parts", 3, "text"]), /no text at/);
    bad((p) => (p.spans[0].path = ["properties", "nothing", "here"]), /no such place/);
    bad((p) => ((p.events[0].properties as Record<string, unknown>).words = "kept"), /no empty text there/);
    bad((p) => (p.events = []), /no such event/);
  });
});

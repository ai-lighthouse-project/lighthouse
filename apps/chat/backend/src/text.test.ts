// Python's ways with text, as @lighthouse/turns' text.ts keeps them for Chat's backend's view (chat_view.py's, data.py's):
// a string's length and its first n characters in code points, Python's whitespace, data.py's `_said` and `_clip`.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { clip, pyLen, pySlice, said, words } from "@lighthouse/turns/text";

describe("Python's ways with text", () => {
  it("counts and cuts in code points, splits on Python's whitespace", () => {
    assert.equal(pyLen("a😀b"), 3);
    assert.equal(pySlice("a😀bc", 2), "a😀");
    assert.deepEqual(words(" a\x1fb  c "), ["a", "b", "c"]);
    assert.equal(said("  !ls   -la "), "! ls -la");
  });
  it("clips as data.py's _clip, a string cut by a preview counted whole", () => {
    assert.equal(clip("x".repeat(5), 3), "xxx\n… (2 more characters)");
    assert.deepEqual(clip({ a: ["yyyy"] }, 3, new Map([["/a/0", 1500]])), { a: ["yyy\n… (1,497 more characters)"] });
  });
});

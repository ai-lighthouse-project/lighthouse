import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { signature, terminalOutput, type Printed } from "../src/agents/pane/details.ts";

describe("a terminal's output", () => {
  it("comes as it is printed: a look with nothing a keep-alive's moment, then its exit", async () => {
    const looks: ([Buffer, number, boolean, number | null] | null)[] = [
      [Buffer.from("ready"), 5, true, null],
      [Buffer.alloc(0), 5, false, null],
      [Buffer.from("!"), 6, false, null],
      [Buffer.alloc(0), 6, false, 3],
    ];
    const since: number[] = [];
    const printed: Printed = async (_t, s) => {
      since.push(s);
      return looks.shift() ?? null;
    };
    const got = [];
    for await (const x of terminalOutput(printed, "t", 0)) got.push(x);
    assert.deepEqual(got, [
      ["out", { data: Buffer.from("ready"), at: 5, reset: true }],
      null,
      ["out", { data: Buffer.from("!"), at: 6, reset: false }],
      ["exit", { code: 3 }],
    ]);
    assert.deepEqual(since, [-1, 5, 5, 6]);
  });

  it("says none where there is no terminal, and exit once one goes", async () => {
    const none = [];
    for await (const x of terminalOutput(async () => null, "t", 0)) none.push(x);
    assert.deepEqual(none, [["none", { code: null }]]);
    const looks = [[Buffer.from("x"), 1, false, null] as [Buffer, number, boolean, null], null];
    const gone = [];
    for await (const x of terminalOutput(async () => looks.shift() ?? null, "t", 0)) gone.push(x);
    assert.deepEqual(gone[1], ["exit", { code: null }]);
  });
});

describe("a stream's signature", () => {
  it("is the value less its `now`, its keys in order at every depth", () => {
    assert.equal(signature({ b: 1, a: { d: 2, c: 3 }, now: 5 }), signature({ a: { c: 3, d: 2 }, b: 1, now: 9 }));
    assert.notEqual(signature({ a: 1 }), signature({ a: 2 }));
    assert.equal(signature(null), "null");
  });
});

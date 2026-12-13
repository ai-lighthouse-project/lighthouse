import { describe, expect, it } from "vitest";
import { bgLines } from "./bg";

describe("what an agent still runs, as its row says it", () => {
  it("a line for the tasks it waits on, one of their own for those it left running, none for nothing", () => {
    expect(bgLines([])).toEqual([]);
    const tests = { id: "b1", label: "Run the tests", waited_on: true };
    const said = { id: "b2", label: "Build" }; // (its call did not say: waited on)
    const server = { id: "b3", label: "Serve the docs preview", waited_on: false };
    expect(bgLines([tests, server, said]).map((l) => [l.text, l.left])).toEqual([
      ["2 in background · Run the tests, Build", false],
      ["1 left running · Serve the docs preview", true],
    ]);
    expect(bgLines([server]).map((l) => l.text)).toEqual(["1 left running · Serve the docs preview"]);
  });
});

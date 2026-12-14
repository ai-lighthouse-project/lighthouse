// (app protocol 1.25) An agent's ui.drag item names it both ways, `agent` and `channel`, whichever a panel gave
// (drag.ts's agentNamed): what a drop is handed, as the page's own drags say it (moves.ts).
import { describe, expect, it } from "vitest";
import { agentNamed } from "./drag";

describe("agentNamed", () => {
  it("names a dragged agent both ways, whichever it was given", () => {
    expect(agentNamed({ kind: "actor", channel: "c1", group: "g" })).toEqual({
      kind: "actor",
      channel: "c1",
      agent: "c1",
      group: "g",
    });
    expect(agentNamed({ kind: "actor", agent: "c1" })).toEqual({ kind: "actor", channel: "c1", agent: "c1" });
    expect(agentNamed({ kind: "actor", channel: "c1", agent: "c1" })).toEqual({
      kind: "actor",
      channel: "c1",
      agent: "c1",
    });
  });
  it("refuses an item naming two agents, and leaves every other kind as it is", () => {
    expect(() => agentNamed({ kind: "actor", channel: "c1", agent: "c2" })).toThrow(/two agents/);
    const file = { kind: "file", path: "/w/a", channel: "x" };
    expect(agentNamed(file)).toBe(file);
  });
});

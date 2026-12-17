// (1.18, DESIGN.md step 44.6) agents.list's `own`: whether the agent is one the instance's app made for it (its
// [[agents]], or one agents.start started attached: own_agents.ts's table) -- an agent attached otherwise, another
// instance's own and the group's others under `all` not.
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { Calls } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";

type Row = Record<string, unknown>;

const home = {
  gatherers: [
    {
      name: "g",
      agents: [
        { channel: "c-own", name: { text: "Desk" }, cwd: "/w" },
        { channel: "c-attached", name: "Ann" },
        { channel: "c-other", name: "Bo" },
        { channel: "c-theirs", name: "Cy" },
      ],
    },
  ],
};

function desk(): CallContext {
  return {
    who: {
      name: "desk",
      manifest: { name: "desk", label: "Desk", capabilities: { actors: true } },
      firstParty: false,
      instanced: true,
      serves: null,
    },
    instance: { id: "i", app: "desk", gatherer: "g", folder: "/w" },
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  } as unknown as CallContext;
}

describe("(1.18) agents.list's own", () => {
  it("says of each agent whether it is the instance's own, and of every other not", async () => {
    const p = {
      home: { read: async () => home },
      attached: () => ["c-own", "c-attached"],
      apps: { ownAgents: { ofInstance: (i: string) => (i === "i" ? ["c-own"] : ["c-theirs"]) } }, // (another's own)
    } as unknown as AgentsParts;
    const list = new Calls(p, new Pane(p)).answers()["agents.list"];
    const own = (rows: unknown) => (rows as Row[]).map((r) => [r.channel, r.name, r.own]);
    assert.deepEqual(own(await list(desk(), {})), [
      ["c-own", "Desk", true],
      ["c-attached", "Ann", false], // (attached, not made by its app)
    ]);
    assert.deepEqual(own(await list(desk(), { all: true })), [
      ["c-own", "Desk", true],
      ["c-attached", "Ann", false],
      ["c-other", "Bo", false],
      ["c-theirs", "Cy", false],
    ]);
  });
});

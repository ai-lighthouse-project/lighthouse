// (1.19, DESIGN.md step 44.7) agents.close: an app's closes one of its instance's own agents alone (own_agents.ts's
// Messenger `closeOf`: refused for any other agent, 403), as the list's × closes one; Chat's (the system tier's) any
// agent, AgentAPI's stop -- the same call by name, answered by calls.ts for both.
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { Calls } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { Messenger } from "../src/apps/own_agents.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { OwnAgents } from "../src/interfaces/apps.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";
import type { Bound, CallContext } from "../src/interfaces/dispatch.ts";
import { inst } from "./agent_tools_parts.ts";

type Row = Record<string, unknown>;

function ctx(instance: Bound | null, caps: Row, firstParty: boolean, name: string): CallContext {
  return {
    who: { name, manifest: { name, label: name, capabilities: caps }, firstParty, instanced: true, serves: null },
    instance,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  } as unknown as CallContext;
}

/** The agent layer's calls, each asked recorded: `discard` refused for one that has had a turn (all but "fresh"). */
function layer() {
  const asked: string[] = [];
  const agents = {
    call: async (op: string, args: Row) => {
      asked.push(`${op} ${String(args.agent)}`);
      if (op === "discard" && args.agent !== "fresh") throw new Error("it has already had a turn. Close it instead.");
      return null;
    },
  } as unknown as AgentCalls;
  return { agents, asked };
}

describe("(1.19) agents.close", () => {
  it("an app's: one of its instance's own closed -- forgotten if never messaged, else stopped -- any other refused", async () => {
    const { agents, asked } = layer();
    const own = { ofInstance: (i: string) => (i === "i" ? ["job", "fresh"] : ["theirs"]) } as unknown as OwnAgents;
    const messenger = new Messenger(agents, own, () => ({}) as never);
    const p = {
      agents,
      instance: (b: Bound) => inst(b.id, b.app),
      apps: { messenger }, // (its closeOf, as apps/' Apps hands it to agents/)
    } as unknown as AgentsParts;
    const close = new Calls(p, new Pane(p)).answers()["agents.close"];
    const app = ctx({ id: "i", app: "scribe", gatherer: "g" } as Bound, { message_agents: true }, false, "Scribe");
    assert.equal(await close(app, { channel: "job" }), null);
    assert.equal(await close(app, { channel: "fresh" }), null);
    for (const other of ["theirs", "c-of-the-group"])
      await assert.rejects(Promise.resolve(close(app, { channel: other })), {
        status: 403,
        message: `${other}: not one of this Scribe's own agents -- an app closes only its own`,
      });
    assert.deepEqual(asked, ["discard job", "stop job", "discard fresh"]);
  });

  it("Chat's (a first party app asking `chat`): any agent, AgentAPI's stop", async () => {
    const { agents, asked } = layer();
    const p = {
      agents,
      apps: { messenger: { closeOf: async () => assert.fail("not an app's") } },
    } as unknown as AgentsParts;
    const close = new Calls(p, new Pane(p)).answers()["agents.close"];
    assert.equal(await close(ctx(null, { chat: true }, true, "chat"), { channel: "anyone" }), null);
    assert.deepEqual(asked, ["stop anyone"]);
  });
});

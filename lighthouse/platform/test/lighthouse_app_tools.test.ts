// (37.3b) The lighthouse app's actors_* tools are the agent calls agents always called by these names: each, as the app's
// manifest lists it (by its name as written, its one instance: nothing to choose), the tool the platform listed of
// the agent call before -- its description (agent_api.json's for_agents), its parameters as JSON Schema (`actor` the
// platform's) -- so nothing agents are given changes as the app takes them over; and actors_wait waits (1.15).
import assert from "node:assert/strict";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { toolMcp } from "@lighthouse/protocol";
import { loadManifest } from "@lighthouse/protocol/node";
import { toolsOf } from "../src/agents/actor_tools.ts";
import { AGENT_CALLS } from "../src/connections/services/agent_service.ts";

const APP = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "apps", "lighthouse");

describe("(37.3b) the lighthouse app's agents_* tools", () => {
  it("are, as agents are given them, the agent calls' tools of before: names, words and parameters", () => {
    const m = loadManifest(APP);
    const before = toolsOf(AGENT_CALLS);
    const now = m.tools
      .filter((t) => t.name.startsWith("agents_") && before.some((b) => b.name === t.name))
      .map((t) => toolMcp(t, m.name, m.label, m.exact_tool_names, m.access === "all"));
    assert.deepEqual(now.map((t) => t.name).sort(), before.map((t) => t.name).sort());
    for (const b of before)
      // (word for word, the app's label before each, as every app tool's)
      assert.deepEqual(
        now.find((t) => t.name === b.name),
        { ...b, description: `${m.label}: ${b.description}` },
        b.name,
      );
    assert.equal(m.tools.find((t) => t.name === "agents_wait")?.waits, "seconds");
  });
});

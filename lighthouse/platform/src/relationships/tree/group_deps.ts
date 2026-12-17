// (Step 35) What tree.set_group and tree.regroup (tree/calls.ts) are given of the rest of relationships/: a folder's
// group setting kept, the group each actor or app window is in, the home's start group.
import type { AgentCalls } from "../../interfaces/services.ts";
import type { Agents } from "../agent_calls.ts";
import { appItem } from "../tasks.ts";
import type { Kept } from "./storage.ts";

export function groupDeps(
  r: { agents: Agents; instances: { groups(): Map<string, string> }; kept: Kept },
  calls: AgentCalls,
) {
  /** The group each of `items` is in: an actor's, as the agent layer's home lists it (every actor, the platform's
   * sessions or not); an app window's ("app:<id>"), its instance's. */
  const groupsOf = async (items: readonly string[]): Promise<Map<string, string>> => {
    const out = new Map<string, string>();
    const want = new Set(items);
    const home = (await r.agents.homeAgents()) as { gatherers?: { name: string; agents?: { channel: string }[] }[] };
    for (const g of home.gatherers ?? [])
      for (const a of g.agents ?? []) if (want.has(a.channel)) out.set(a.channel, g.name);
    for (const [id, g] of r.instances.groups()) if (want.has(appItem(id))) out.set(appItem(id), g);
    return out;
  };
  return {
    keepGroup: (node: string, group: string | null) => r.kept.setGroup(node, group),
    groupsOf,
    startGroup: async () =>
      String(((await calls.call("start_options", {})) as { start_group?: string } | null)?.start_group || "default"),
  };
}

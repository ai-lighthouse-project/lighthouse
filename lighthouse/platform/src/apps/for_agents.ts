// Which apps agents are given, as their manifests say (moved from the tool gateway's tools.ts, DESIGN.md "Step 15b",
// step 4): what agents/tools.ts tells and offers agents is made of these.
//
//     forAgents(apps, firstParty)   the apps an agent may be told of: every app found, the same for every group (there
//                                   is no turning one off in a group), but those the page shows itself (a system slot's)
//                                   -- unless it is for every agent (access "all", 1.13: Chat, its chat_say) -- and
//                                   those that come with Lighthouse and give agents nothing (no tool, no instructions:
//                                   Settings), and the executors -- by name
//     executorsOf(apps)             the apps with the [executor] role (DESIGN.md, step 23), by name: whose tools run
//                                   agents' machine tools, offered to no agent by name
//     isExecutorTool(name, ex)      whether `name` (`<app>_<tool>`) is one of the executors' tools
import { ALL, splitToolName, SYSTEM_SLOTS, toolOf, type Manifest } from "@lighthouse/protocol";
import { sortedStrings } from "../shared/order.ts";

/** (2026-12-15) `others`: the apps other Lighthouse instances host (apps_there.ts), added to those found here. */
export function forAgents(
  apps: Map<string, Manifest>,
  firstParty: (m: Manifest) => boolean,
  others?: { forAgents(here: Manifest[]): Manifest[] } | null,
): Manifest[] {
  const out: Manifest[] = [];
  for (const name of sortedStrings(apps.keys())) {
    const m = apps.get(name) as Manifest;
    const shipped = firstParty(m);
    if ((SYSTEM_SLOTS as readonly string[]).includes(m.slot) && shipped && m.access !== ALL) continue; // (the page's own)
    if (shipped && !m.tools.length && !m.instructions.trim()) continue;
    if (m.executor) continue; // (an executor's tools: its translations', no agent's by name)
    out.push(m);
  }
  return others ? others.forAgents(out) : out;
}

export function executorsOf(apps: Map<string, Manifest>): Manifest[] {
  return [...apps.keys()]
    .sort()
    .map((n) => apps.get(n) as Manifest)
    .filter((m) => m.executor);
}

export function isExecutorTool(name: string, executors: readonly Manifest[]): boolean {
  const split = splitToolName(
    name,
    executors.map((m) => m.name),
  );
  return split !== null && toolOf(executors.find((m) => m.name === split[0]) as Manifest, split[1]) !== null;
}

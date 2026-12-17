// A home for the Monitor's tests: its actors and groups as the home has them, and what the rules read of it.
import { actorOf, gathererOf, harnessInfoOf } from "@lighthouse/ui/home/testing";
import { key, type MonCtx } from "./rules";
import type { Actor, Gatherer, Home } from "./types";

/** An actor of group `g`, at rest, seen: its key set as the panel sets it. */
export const actor = (g: string, channel: string, more: Partial<Actor> = {}): Actor => ({
  ...actorOf(channel, { last: 100 }),
  key: key(g, channel),
  ...more,
});

export const gatherer = (name: string, agents: Actor[], more: Partial<Gatherer> = {}): Gatherer => ({
  ...gathererOf(name, [], { last: 1000 }),
  agents,
  ...more,
});

/** A home of `gatherers` (its clock at 2000), `more` over it. */
export const homeOf = (gatherers: Gatherer[], more: Partial<Home> = {}): Home => ({
  now: 2000,
  gatherers,
  saved: {},
  nodes: [],
  items: {},
  seen: {},
  harness_info: { claude: harnessInfoOf({ label: "Claude Code", mark: null }) },
  ...more,
});

/** What the rules read of `home`: every actor seen as of its last activity, unless `seenAt` says otherwise. */
export function ctxOf(home: Home, seenAt: Record<string, number> = {}): MonCtx {
  const seen: Record<string, number> = {};
  for (const g of home.gatherers) for (const a of g.agents) if (a.last) seen[key(g.name, a.channel)] = a.last;
  return { home, seenAt: { ...seen, ...seenAt }, now: () => 2000 };
}

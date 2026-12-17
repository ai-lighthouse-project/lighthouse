// Changes of groups (application_layer/server/folders/groups.py's; since S2 of step 35's untie, apart from the list):
// who shares context with whom is the agent layer's -- AgentAPI's `move`, `merge_groups`, `split_group`, `make_group`
// -- and a group is no place in the list, so none of these files, moves or makes anything there: each actor and app
// window stays where it is filed (tree/filing.ts).
//
//     plan(gatherer, to, items)     what a move would do, for the page to ask first: AgentAPI's `move_plan`
//     move(gatherer, to, items)     it done: AgentAPI's `move` -> {actors, apps, joined, from, to}
//     alone(gatherer, channel)      an actor taken out of every group (AgentAPI's `split_group` of one): on its own
//     make(title)                   a new group, with no actor yet (AgentAPI's `make_group`)
//     mergePlan / merge(gatherer, to)   every actor and app of `gatherer` put in `to` (AgentAPI's `merge_groups`),
//                                   `gatherer` gone; each folder coordinator stays over its folder
//
// A refusal of the list's is a FolderError, thrown before anything changes; one of the agent layer's is AgentAPI's
// Refused, thrown as it gives it.
import { quoted } from "../shared/text.ts";
import type { Agents, Row } from "./agent_calls.ts";
import { FolderError } from "./errors.ts";
import { folderName } from "./tree/folders.ts";

export const ALONE = "self:";

export function isAlone(group: unknown): boolean {
  return String(group || "").startsWith(ALONE);
}

export class Groups {
  private agents: Agents;
  constructor(agents: Agents) {
    this.agents = agents;
  }

  private async check(gatherer: string, to: string): Promise<void> {
    if (to === gatherer) throw new FolderError(`already in ${to}`);
    if (!(await this.agents.groupNames()).includes(to)) throw new FolderError(`no group ${quoted(to)}`);
  }

  async plan(gatherer: string, to: string, items: Iterable<string>): Promise<Row> {
    await this.check(gatherer, to);
    const got = await this.agents.movePlan([...items].map(String).sort(), to, gatherer);
    const rest = Object.fromEntries(Object.entries(got).filter(([k]) => !["actors", "from", "to"].includes(k)));
    return { actors: got.actors, from: got.from, to: got.to, ...rest };
  }

  async move(gatherer: string, to: string, items: Iterable<string>): Promise<Row> {
    await this.check(gatherer, to);
    return this.agents.move([...items].map(String).sort(), to, gatherer);
  }

  async alone(gatherer: string, channel: string): Promise<Row> {
    return this.agents.splitGroup(gatherer, [String(channel || "").trim()], null);
  }

  async make(title: unknown): Promise<Row> {
    return this.agents.makeGroup(folderName(title), true);
  }

  private async merging(gatherer: string, to: string): Promise<void> {
    await this.check(gatherer, to);
    if (isAlone(gatherer) || isAlone(to))
      throw new FolderError("an agent on its own can only join a group by moving into it");
  }

  /** What `merge` would do, for the page to ask first (AgentAPI's `merge_plan`). */
  async mergePlan(gatherer: string, to: string): Promise<Row> {
    await this.merging(gatherer, to);
    const got = await this.agents.mergePlan(gatherer, to);
    const rest = Object.fromEntries(Object.entries(got).filter(([k]) => !["from", "to"].includes(k)));
    return { from: got.from, to: got.to, ...rest };
  }

  /** The merge done (module doc) -> {group: `to`, actors, apps, joined, from}. Nothing in the list moves. */
  async merge(gatherer: string, to: string): Promise<Row> {
    await this.merging(gatherer, to);
    const merged = await this.agents.mergeGroups(gatherer, to);
    return {
      group: merged.group,
      actors: merged.actors,
      apps: merged.apps,
      joined: merged.joined,
      from: gatherer,
    };
  }
}

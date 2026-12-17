// ACCESS (application_layer/server/access.py): which app instances an agent may use, checked at every call (the
// gateway's, an app's call) -- not by what the agent was given when it started, which is only what it was told then.
//
// (2026-12-10, DESIGN.md step 44: no task-based access) An agent may use every instance of its own group,
// whatever its app's `access` -- the task it is in, or none, changes nothing -- and the one instance of each app for
// every agent (access "all", the home's own). Nothing of another group. Its group's coordinator agent (one the user
// started, `coordinatesGroup`; not a lead, step 26: an actor made the coordinator agent of its subagents' folder, its
// row marked `lead` by relationships.ts's `marked`) is said to use them as it (`LEAD_WHY`).
//
// But an executor's window (the [executor] role, step 23), which runs agents' machine tools: only the agent whose tools
// it runs, as serving.ts's executor rule picks it (`executorOf`, handed in) -- its own executor (step 25), its task's,
// or its Local executor -- and the coordinator agent.
//
// Nothing else gives access: an agent attached to an instance outside its task (what `task_links.link` once made when
// an agent used an app another task held) is detached when its group is read (task_links.ts's `onLoad`).
//
//     why(row, instance)          why the session `row` may use `instance` -- "your app" (an app's own agent's), "your group",
//                                 "you coordinate this group", "your executor" -- else null
//     usable(row, app)            the instances it may use now (of `app`), each with why: [[Instance, why]]
//
// What an agent may use is no longer told it as it changes (the "You can now use ...: it is in your task" messages of
// before, kept as `app_access` records): every instance of its group is its to use, apps_mine its list.
import { ALL } from "@lighthouse/protocol";
import { HOME_GROUP as HOME } from "../../interfaces/apps.ts";
import { channelsOf, coordinatesGroup } from "../../interfaces/agents.ts";
import type { Agents, Row } from "../agent_calls.ts";
import type { Host, Instance } from "../apps_seen.ts";
import { appItem, type GroupTasks, type Tasks } from "../tasks.ts";

export const GROUP = "group";
export const TASK = "task";
export const LEAD_WHY = "you coordinate this group";
export const GROUP_WHY = "your group";
/** (DESIGN.md step 44) Why an app's own agent may use its app's instance: the record of the two (a task, kept for that
 * alone) holds both. */
export const OWN_WHY = "your app";
/** (1.13) Why an agent may use an app for every agent (access "all"): it is one. */
export const ALL_WHY = "every agent";
/** Why an agent may use the window that runs its machine tools (serving.ts's executor rule), where nothing else lets
 * it: its own executor or its Local executor, in no task of its. */
export const EXECUTOR_WHY = "your executor";
export const STREAM = "Apps"; // the stream an access change is told in, as the agent reads it
export const AUTHOR = "ag";
// The channels a session is known by (its own, and the one it was started under: a codex session's), and whether it
// is its group's coordinator agent (every instance of its group): interfaces/agents.ts's, as agents/' tools read them.
export { channelsOf, coordinatesGroup };

export class Access {
  private host: () => Host | null;
  private tasks: Tasks;
  private agents: Agents;
  private executorOf: (row: Row, known: GroupTasks) => Instance | null;

  /** `executorOf`: the window that runs the machine tools of the agent of a row, as held (serving.ts's rule). */
  constructor(
    host: () => Host | null,
    tasks: Tasks,
    agents: Agents,
    executorOf: (row: Row, known: GroupTasks) => Instance | null = () => null,
  ) {
    this.host = host;
    this.tasks = tasks;
    this.agents = agents;
    this.executorOf = executorOf;
  }

  private manifest(app: string) {
    return this.host()?.app(app) ?? null;
  }

  /** Why the session `row` may use `instance` (module doc), else null. `known`: its group's tasks, read already. */
  why(row: Row, instance: Instance, known?: GroupTasks): string | null {
    const g = row.gatherer as string;
    const m = this.manifest(instance.app);
    if (m !== null && m.access === ALL && instance.gatherer === HOME) return ALL_WHY; // (1.14: its one instance)
    if (!g || instance.gatherer !== g) return null;
    if (m === null) return null;
    if (coordinatesGroup(row)) return LEAD_WHY;
    const got = known ?? this.tasks.of(g);
    const mine = channelsOf(row)
      .map((c) => got.tasked[c])
      .find((t) => t !== undefined);
    if (mine !== undefined && got.tasked[appItem(instance.id)] === mine) return OWN_WHY; // (its app's own agent)
    if (m.executor) return this.executorOf(row, got)?.id === instance.id ? EXECUTOR_WHY : null; // (another's: never)
    return GROUP_WHY;
  }

  /** The group of the agent `channel` is (its session's, the one it was started under), else null: no session known. */
  async groupOf(channel: string): Promise<string | null> {
    const row = (await this.agents.sessions()).find((r) => channel && channelsOf(r).includes(channel));
    return row ? String(row.gatherer ?? "") : null;
  }

  /** The session a channel is (its own id, or the one it was started under), else one known only by its channel. */
  async rowOf(gatherer: string, channel: string): Promise<Row> {
    const rows = await this.agents.sessions();
    return rows.find((r) => channel && channelsOf(r).includes(channel)) ?? { gatherer, session_id: channel };
  }

  /** Whether the agent calling ({gatherer, channel}) may use `instance` (at every call): a session the platform knows,
   * as `why` says; one known only by its channel (no session of the platform's) as before 2026-12-10 -- an instance
   * of its own task, the one instance of an app for every agent, and an instance of an app every agent of its group
   * uses (access "group": an app's own test calls it as such a channel) -- never a "task" app's instance outside its
   * task, nor an executor's window, so a channel no agent is (an app's events asked for "nobody") reads no task app's. */
  async mayUse(instance: Instance, caller: { gatherer: string; channel: string | null }): Promise<boolean> {
    const channel = caller.channel;
    if (!channel) return false;
    const row = (await this.agents.sessions()).find((r) => channelsOf(r).includes(channel));
    if (row !== undefined) return this.why(row, instance) !== null;
    const m = this.manifest(instance.app);
    if (m !== null && m.access === ALL && instance.gatherer === HOME) return true;
    if (m !== null && m.access === GROUP && !m.executor && instance.gatherer === caller.gatherer) return true;
    const known = this.tasks.of(caller.gatherer);
    const tid = known.tasked[channel];
    return instance.gatherer === caller.gatherer && tid !== undefined && known.tasked[appItem(instance.id)] === tid;
  }

  /** The instances the session `row` may use now (of `app`), as they were opened, each with why. */
  async usable(row: Row, app: string | null = null): Promise<[Instance, string][]> {
    const host = this.host();
    if (!host || !row.gatherer) return [];
    const g = String(row.gatherer);
    const known = this.tasks.of(g);
    const out: [Instance, string][] = [];
    for (const i of await host.instancesOf(g, app)) {
      const w = this.why(row, i, known);
      if (w) out.push([i, w]);
    }
    return out;
  }

  /** An instance as an agent reads it: its app's label, its name (the user's, else its title), and its id. */
  shown(instance: Instance): string {
    const m = this.manifest(instance.app);
    const label = m !== null ? m.label : instance.app;
    const name = instance.name || instance.title;
    return name ? `${label} '${name}' (id ${instance.id})` : `${label} (id ${instance.id})`;
  }

  /** Whether an agent has had a model call (AgentAPI's `has_calls`): one that has not is given what it may use when
   * it starts, and told nothing before -- a message in its channel would make it a conversation before its first. */
  async started(gatherer: string, channel: string): Promise<boolean> {
    try {
      return !!(await this.agents.hasCalls(channel, gatherer));
    } catch {
      return false;
    }
  }
}

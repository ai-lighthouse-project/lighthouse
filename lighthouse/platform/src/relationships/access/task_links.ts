// TASK LINKS (application_layer/server/task_links.py): attachment follows a task's membership (tasks.ts). Within a
// task every agent is attached to every app -- given its tools, told what the reader does in it (the host's
// `attach`) -- so an item joining a task attaches it to the task's others, and one leaving it detaches it from them.
// Each change of the tasks goes through here (`change`), which attaches and detaches what the change asks, and has the
// page told (`ring`).
//
// (DESIGN.md step 44) A TASK IS NOW AN APP'S RECORD OF ITS OWN AGENTS -- kept under its old name, inside the platform
// alone, so the list and the page draw an app with its agents as they drew a task: what no user and no agent is told
// of. Only an app forms one: its own agents put with it (`link`, from apps/own_agents.ts); nothing else adds to a task
// or takes from one (relationships.ts's taskChange, windows.ts's attach and detach refuse). As a group's records are
// read (`onLoad`), every item of a task that is not an app with its own agents there is taken out of it, filed where
// the task is (`ownOnly`): the migration of the tasks the reader once made, and the rule kept after. An agent's own
// executor (step 25) is in no task: its window's `agent` says whose it is.
//
//     link(g, instance, channel, move, file)
//                                        an app's own agent put with its instance: the app, in no task, put in the
//                                        agent's -- a task of the two, the agent in none -- else the agent, in none,
//                                        put in the app's; both in tasks already, the agent moved to the app's only
//                                        when `move`, else nothing -> whether the two are in one task now, attached.
//                                        (DESIGN.md 44.8) `file`: one the app made itself -- a task of the two made
//                                        now is filed in the App agents folder (tree/app_agents.ts)
//     closed(g, instance)                an app's instance closed: out of its task
//     onLoad(g)                          the host's records of a gatherer read: a gatherer agent's attachments dropped;
//                                        once, the items sharing an app made one task (tasks.ts's `group`, what was
//                                        kept before apps were items); every task an app and its own agents alone
//                                        (`ownOnly`); every attachment of an agent to an app outside its task dropped;
//                                        once, its tasks filed nowhere put in the App agents folder (tasks.ts's
//                                        `appAgents`)
//
// An instance of an app every agent of its group may use (its manifest's `access = "group"`) is in no task either
// (`taskable`): one found in a task is taken out of it as its group is read. A gatherer's own agent (a coordinator:
// AgentAPI's COORDINATOR role) is attached to no app (`attachable`, the host's check): it reaches every app without.
import type { Access } from "./access.ts";
import { channelsOf, coordinatesGroup, GROUP } from "./access.ts";
import type { Agents, Row } from "../agent_calls.ts";
import type { AppPolicy } from "./placing.ts";
import type { Host } from "../apps_seen.ts";
import { appItem, appOf, type Tasks } from "../tasks.ts";
import { taskNode } from "../tree/nodes.ts";

export class TaskLinks {
  private host: () => Host | null;
  private tasks: Tasks;
  private access: Access;
  private policy: AppPolicy;
  private agents: Agents;
  private ring: () => void;
  private ownOf: (instance: string) => string[];

  /** `ownOf`: the agents an app's instance has as its own (apps/own_agents.ts's table). */
  constructor(
    host: () => Host | null,
    tasks: Tasks,
    access: Access,
    policy: AppPolicy,
    agents: Agents,
    ring: () => void,
    ownOf: (instance: string) => string[] = () => [],
  ) {
    this.host = host;
    this.tasks = tasks;
    this.access = access;
    this.policy = policy;
    this.agents = agents;
    this.ring = ring;
    this.ownOf = ownOf;
  }

  private rows(): Promise<Row[]> {
    return this.agents.sessions();
  }

  /** Whether `channel` is a gatherer's own agent's (a lead's is not: its row marked). */
  async coordinator(channel: string): Promise<boolean> {
    return (await this.rows()).some(
      (r) => coordinatesGroup(r) && (channel === r.session_id || channel === r.started_as),
    );
  }

  /** Whether the agent `channel` may be attached to an app (the host's `attachable`): any but a gatherer's own. */
  async attachable(_gatherer: string, channel: string): Promise<boolean> {
    return !(await this.coordinator(channel));
  }

  /** The attachments made to follow the change from `before` to `after` ({item: task id}): each agent and app now in
   * one task attached, each that were in one and are no longer detached -> {channel: [instance ids attached]}. Those
   * whose task did not change are left as they are. No apps hosted: nothing. */
  async sync(
    gatherer: string,
    before: Record<string, number>,
    after: Record<string, number>,
  ): Promise<Record<string, string[]>> {
    const host = this.host();
    if (!host) return {};
    const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
    const changed = new Set([...keys].filter((x) => before[x] !== after[x]));
    const near = new Set(changed);
    for (const x of changed)
      for (const m of [before, after])
        if (m[x] !== undefined) for (const [y, t] of Object.entries(m)) if (t === m[x]) near.add(y);
    const attached: Record<string, string[]> = {};
    const agents = [...near].filter((y) => appOf(y) === null).sort(cmpStr);
    const apps = [...near].filter((y) => appOf(y) !== null).sort(cmpStr);
    for (const c of agents) {
      if (await this.coordinator(c)) continue; // it reaches every app without being attached (module doc)
      for (const a of apps) {
        if (!changed.has(c) && !changed.has(a)) continue;
        const now = after[c] !== undefined && after[c] === after[a];
        const was = before[c] !== undefined && before[c] === before[a];
        const iid = appOf(a) as string;
        try {
          if (now && !was) {
            await host.attach(gatherer, iid, c, "task");
            (attached[c] ??= []).push(iid);
          } else if (was && !now) await host.detach(gatherer, iid, c, "task");
        } catch (err) {
          if ((err as Error)?.name === "AppError") continue; // its instance closed meanwhile: nothing to attach
          throw err;
        }
      }
    }
    return attached;
  }

  /** `fn()`, a change of the gatherer's tasks (tasks.ts), each agent's own executor put where its agent is then
   * (`follow`), the attachments made to follow it (`sync`), the page told -> [what `fn` returned, the attachments
   * made]. */
  async change<T>(gatherer: string, fn: () => T): Promise<[T, Record<string, string[]>]> {
    const host = this.host();
    if (host) await host.instancesOf(gatherer); // its records read first
    const before = { ...this.tasks.of(gatherer).tasked };
    const got = fn();
    const attached = await this.sync(gatherer, before, { ...this.tasks.of(gatherer).tasked });
    this.ring();
    return [got, attached];
  }

  /** Whether `item` may be put in a task: an actor (a gatherer's own agent too, with apps alone: module doc), or an
   * instance of an app whose manifest says `access = "task"` -- not one every agent of its group may use (module doc).
   * An instance this host doesn't know, or of an app it can't find: as a task app's. */
  async taskable(_gatherer: string, item: string): Promise<boolean> {
    const iid = appOf(item);
    if (iid === null) return true;
    const host = this.host();
    if (!host) return true;
    const inst = host.held(iid);
    const hosted = inst ? host.app(inst.app) : null;
    return hosted === null || hosted.access !== GROUP;
  }

  /** Of `items`, those that may not be put in a task (`taskable`). */
  async untaskable(gatherer: string, items: Iterable<unknown>): Promise<string[]> {
    const out: string[] = [];
    for (const x of items) if (!(await this.taskable(gatherer, String(x)))) out.push(String(x));
    return out;
  }

  /** Of `items`, the apps' instances that adding to an actor or a task doesn't put in it ("folder" or "no"), by their
   * apps' labels. */
  keptOut(gatherer: string, items: Iterable<unknown>): string[] {
    const host = this.host();
    const out: string[] = [];
    for (const raw of items) {
      const x = String(raw);
      const iid = appOf(x);
      if (iid !== null && ![null, "join"].includes(this.policy.ofItem(host, gatherer, x))) {
        const inst = host?.held(iid);
        const app = inst ? host?.app(inst.app) : null;
        out.push(app ? app.label : x);
      }
    }
    return out;
  }

  /** An agent to be attached to an app's instance (module doc) -> whether they are in one task now, attached. An app
   * every agent of the group may use: never (it is in no task), whoever asks. */
  async link(gatherer: string, instance: string, channel: string, move = false, file = false): Promise<boolean> {
    if (!channel || (await this.coordinator(channel)) || !(await this.taskable(gatherer, appItem(instance))))
      return false;
    const item = appItem(instance);
    const has = this.tasks.of(gatherer).tasked;
    const mine = await this.taskOf(has, channel);
    const its = has[item] ?? null;
    if (its !== null && mine === its) {
      await this.host()?.attach(gatherer, instance, channel, "task");
      return true;
    }
    if (its === null) {
      await this.change(gatherer, () => this.tasks.add(gatherer, channel, [item]));
      if (file && mine === null) this.toAppAgents(gatherer, item); // (a task of the two, made now)
    } else if (mine === null || move) await this.change(gatherer, () => this.tasks.add(gatherer, item, [channel]));
    else return false;
    return true;
  }

  /** (DESIGN.md 44.8) The task `item` is in put in the App agents folder, the page told. */
  private toAppAgents(gatherer: string, item: string): void {
    const tid = this.tasks.of(gatherer).tasked[item];
    if (tid !== undefined && this.tasks.appAgents.file(taskNode(tid))) this.ring();
  }

  /** (DESIGN.md 44.8) Once for a group, as its records are first read after the update: its tasks filed nowhere (at
   * the list's top) put in the App agents folder (tree/app_agents.ts's `migrate`), the page told -> how many. */
  appAgentsOnce(gatherer: string): number {
    const n = this.tasks.appAgents.migrate(gatherer);
    if (n > 0) this.ring();
    return n;
  }

  /** A channel and the other its session is known by (its own id, the one it was started under). */
  private async aliases(channel: string): Promise<string[]> {
    const row = (await this.rows()).find((r) => channel === r.session_id || channel === r.started_as);
    return row ? channelsOf(row) : [channel];
  }

  private async taskOf(has: Record<string, number>, channel: string): Promise<number | null> {
    for (const c of await this.aliases(channel)) if (c in has) return has[c];
    return null;
  }

  /** (a test's alone: the control route /_test/detach) Agent `channel` taken back out of the instance's task -- what
   * /_test/attach put there (`link`) -- detached from its apps; one in no task with it, detached from it alone. */
  async unlink(gatherer: string, instance: string, channel: string): Promise<void> {
    const has = this.tasks.of(gatherer).tasked;
    const tid = await this.taskOf(has, channel);
    if (tid !== null && has[appItem(instance)] === tid) {
      await this.change(gatherer, () => this.tasks.takeOut(gatherer, [channel]));
      return;
    }
    await this.host()?.detach(gatherer, instance, channel);
  }

  /** (a test's alone: the control route /_test/untask, a browser test's home put back between tests) `items` taken out
   * of the tasks they are in, detached from their apps. */
  async untask(gatherer: string, items: string[]): Promise<void> {
    const known = this.tasks.of(gatherer).tasked;
    const inOne = items.filter((x) => known[x] !== undefined);
    if (inOne.length) await this.change(gatherer, () => this.tasks.takeOut(gatherer, inOne));
  }

  /** An app's instance closed: out of its task (its agents detached already, by the host). */
  closed(gatherer: string, instance: string): void {
    const item = appItem(instance);
    if (this.tasks.taskOf(gatherer, item) !== null) {
      this.tasks.takeOut(gatherer, [item]);
      this.ring();
    }
  }

  /** A gatherer's records read: its own agent's attachments dropped; once, the items sharing an app made one task;
   * every attachment outside a task dropped (module doc). */
  async onLoad(gatherer: string): Promise<void> {
    const host = this.host();
    if (!host) return;
    const lead: [string, string][] = [];
    for (const [i, cs] of host.heldOf(gatherer))
      for (const c of [...cs].sort(cmpStr)) if (await this.coordinator(c)) lead.push([i.id, c]);
    for (const [i, c] of lead)
      try {
        await host.detach(gatherer, i, c, "platform");
      } catch (err) {
        if ((err as Error)?.name !== "AppError") throw err;
      }
    if (!this.tasks.grouped(gatherer)) {
      const links: string[][] = [];
      for (const [i, cs] of host.heldOf(gatherer)) {
        if (!(await this.taskable(gatherer, appItem(i.id)))) continue; // a group's app ties no one together
        const agents: string[] = [];
        for (const c of [...cs].sort(cmpStr)) if (!(await this.coordinator(c))) agents.push(c);
        links.push([appItem(i.id), ...agents]);
      }
      await this.change(gatherer, () => this.tasks.group(gatherer, links));
    }
    const loose = await this.untaskable(
      gatherer,
      Object.keys(this.tasks.of(gatherer).tasked).filter((x) => appOf(x) !== null),
    );
    if (loose.length) await this.change(gatherer, () => this.tasks.takeOut(gatherer, loose)); // a group's app, in a
    //                                                                                          task from before: out
    await this.ownOnly(gatherer);
    this.appAgentsOnce(gatherer);
    await this.strays(gatherer);
  }

  /** (DESIGN.md step 44) Each task holds an app and its own agents alone, what a task is now: the record of them,
   * which only an app forms (`link`, from its own agents). Once for a group, as its records are read after the change
   * (tasks.ts's `migrateOwnOnly`): every other item of one taken out of it, filed where the task is, detached from its
   * apps -- an agent or an app the reader put with another, an agent's own executor (step 25's, in no task now) -- each
   * kept as left by its task but an executor (tasks.ts's `left`: what a screen tab holding the task shows). Done
   * already, or nothing to take out: nothing -> the items taken out. */
  async ownOnly(gatherer: string): Promise<string[]> {
    if (this.tasks.ownOnly(gatherer)) return [];
    const byTask = new Map<number, Set<string>>();
    for (const [item, tid] of Object.entries(this.tasks.of(gatherer).tasked)) {
      if (!byTask.has(tid)) byTask.set(tid, new Set());
      (byTask.get(tid) as Set<string>).add(item);
    }
    const out: string[] = [];
    for (const items of byTask.values()) {
      const keep = new Set<string>();
      for (const x of items) {
        const iid = appOf(x);
        if (iid === null) continue;
        const own: string[] = [];
        for (const agent of this.ownOf(iid)) for (const c of await this.aliases(agent)) if (items.has(c)) own.push(c);
        if (own.length) for (const y of [x, ...own]) keep.add(y);
      }
      for (const x of items) if (!keep.has(x)) out.push(x);
    }
    const host = this.host();
    const executor = (x: string): boolean => {
      const iid = appOf(x);
      const inst = iid === null ? undefined : host?.held(iid);
      return !!inst && !!host?.app(inst.app)?.executor;
    };
    const note = out.filter((x) => !executor(x));
    if (out.length) await this.change(gatherer, () => this.tasks.migrateOwnOnly(gatherer, out, note));
    else this.tasks.migrateOwnOnly(gatherer, [], []); // (marked done alone: nothing changed to tell)
    return out;
  }

  /** Each attachment of an agent to an app's instance outside its task dropped (module doc); the agent told, where it
   * could use the instance only so -> [[instance id, channel]] dropped. */
  async strays(gatherer: string): Promise<[string, string][]> {
    const host = this.host();
    if (!host) return [];
    const has = this.tasks.of(gatherer).tasked;
    const dropped: [string, string][] = [];
    for (const [inst, cs] of host.heldOf(gatherer)) {
      const its = has[appItem(inst.id)];
      for (const c of [...cs].sort(cmpStr)) {
        if (its !== undefined && (await this.taskOf(has, c)) === its) continue;
        try {
          await host.detach(gatherer, inst.id, c, "access");
        } catch (err) {
          if ((err as Error)?.name === "AppError") continue;
          throw err;
        }
        dropped.push([inst.id, c]);
        if (
          this.access.why(await this.access.rowOf(gatherer, c), inst) === null &&
          (await this.access.started(gatherer, c))
        )
          await host.tellAgent(
            gatherer,
            c,
            `You can no longer use ${this.access.shown(inst)}: it is not yours to use.`,
            { can: false, group: gatherer, app: inst.app, instance: inst.id },
          );
      }
    }
    return dropped;
  }
}

function cmpStr(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

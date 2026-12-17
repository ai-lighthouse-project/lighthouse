// The platform's side, as the agent layer's coordination asks it (application_layer/server/application_side.py; the
// agent service's calls back, agent_api.json's `application`): the platform's own records of agents and groups -- the
// user's titles for groups (titles.ts), the tasks (tasks.ts), the list's folders -- and its apps' instances (the host).
// (The saved marks are the marks': it answers `saved`, `save`, `unsave`.)
//
// Told a change of groups (`groups_changed`), it brings its own records along -- the agent layer has made its own by
// then: ag's records, the agents' sessions.
//
//     group_made     the new group given the user's title, where ag named it otherwise
//     agents_moved   of what moved: the attachments it leaves across groups let go (a moved agent of an app that
//                    stays, an agent that stays of an app that moves), the instances replaced by the other group's own
//                    one of their app closed (and out of their tasks); then the platform's own rows of what moved under
//                    the group's name, in one transaction (shared/store.ts's `moveActors`: saved marks, seen marks,
//                    avatars, tasks, folders); then its apps' instances regrouped (`regroup`); then each agent that used
//                    a closed instance attached to the one that replaces it, in its task (task_links.ts's `link`)
//     group_merged   the same of a group merged away -- every instance closed or regrouped -- its rows merged into the
//                    other's (`mergeGroup`: saved, seen, avatars, tasks moved; its title and hiding dropped) before its
//                    instances are regrouped; and what each app keeps for the group carried into the other's (the
//                    host's `folded`)
//
// The rows go before the instances: an instance regrouped is the other group's to whoever reads that group's apps next
// -- its first read among them, which, once, makes each instance there and the agents attached to it one task
// (task_links.ts's `onLoad`): its rows already there, it finds the instance and its agents in their task, and makes
// none of its own of them (made before, the rows moved after would have been there twice). An agent moving with the
// instance of its task, and keeping it, is told nothing of it (access.ts's `moved`).
//
// Told an agent was closed (`agent_closed`, 10.23: every close alike -- the list's x, a folder closed, `lighthouse actors
// close`, a coordinator agent closing a subagent, one closed once its turn is over as it asked), the commands it
// started that still run in its executor are stopped (`closed`: main.ts's, agents/closed_commands.ts) -- the one place
// a close does that, out of the call back's way (it answers at once: the stop asks the agent service again).
//
// Told an agent was discarded (`agent_discarded`: one that never started, forgotten), it lets go of its own rows of it
// -- its saved mark, seen mark, avatar, its place in a task (shared/store.ts's `discardActor`) -- as the agent layer
// did of its own, and of its attachments: detached from each instance of its group (its task's executor window, any
// app of its task), which listed it as attached to it otherwise; and its own executor (step 25: opened for it as it
// started) closed.
//
// What `lighthouse actors` shows of the platform's own: each agent's folder in the list (`marks`: {agent: {"folder": its
// path}}), an app's own agent's app (`app_agents`: own_agents', of the apps found), and where a new actor an agent
// starts goes (`place`, then `placed`: actors.ts's `placeNew` and `fileNew`). The agent layer knows none of it but as
// the application's own. A subagent (`place`'s `subagent`, step 26: leads.ts) is placed by actors.ts's
// `placeSubagent` -- the answer's `lead` ({folder: its path}) where the asker was made the lead of its folder now --
// its `then` {folder, subagent} handed back to `placed`, which files it (`fileSubagent`) and gives it its executor
// where its starter's is (`subagentExecutor`: on its starter's executor's machine, at its folder) -- before its first
// message, which launches it (the agent layer's `actors_new` calls `placed` first). Besides, what an app's move needs:
// whether apps run here (`runs_apps`: a platform serving does), the apps found (`apps`), a group's open instances
// (`app_instances`).
import type { Manifest } from "@lighthouse/protocol";
import { paneHref, SYSTEM_SLOTS } from "@lighthouse/protocol";
import type { Callbacks } from "../interfaces/services.ts";
import type { InstalledApps } from "../interfaces/installer.ts";
import type { Store } from "../shared/store.ts";
import type { Access } from "./access/access.ts";
import { GROUP, TASK } from "./access/access.ts";
import { FolderError, Refused } from "./errors.ts";
import type { ActorCalls, AppInstance } from "./commands/actors.ts";
import { filedIn, pathOf } from "./tree/filing.ts";
import type { Snapshot } from "./tree/nodes.ts";
import type { Host, Instance, OwnAgents } from "./apps_seen.ts";
import type { TaskLinks } from "./access/task_links.ts";
import type { Tasks } from "./tasks.ts";
import type { Titles } from "./titles.ts";

/** Who uses an app's instance, as an agent reads it (the gateway's WHO). */
export const WHO: Readonly<Record<string, string>> = {
  [TASK]: "the agents in its task",
  [GROUP]: "every agent of the group",
};

type Row = Record<string, unknown>;

export type Deps = {
  store: Store;
  titles: Titles;
  tasks: Tasks;
  /** the list's tree now, untied */
  read: () => Snapshot;
  actors: ActorCalls;
  access: Access;
  links: TaskLinks;
  host: () => Host | null;
  own: OwnAgents;
  installed: InstalledApps;
  /** (step 26) the subagent `agent` of `asker` given its own executor where its starter's is (relationships.ts's) */
  subagentExecutor?: (asker: string, agent: string) => Promise<unknown>;
  /** (10.23) an agent closed: the commands its executor runs for it stopped (relationships.ts's `agentClosed`) */
  closed?: (agent: string) => Promise<unknown>;
};

export class Application {
  /** the changes of groups told of */
  changesTold = 0;

  /** A Launcher start may still be opening the executor when its agent is discarded. */
  executorOpening?(agent: string): Promise<void> | undefined;

  private d: Deps;

  constructor(d: Deps) {
    this.d = d;
  }

  /** {item: {folder: its folder's path from the list's top}} of every item filed in a folder (a task's where its task
   * is): the agent layer reads its group's actors among them (S2 of step 35's untie: a folder is no group's). */
  marks(group: string): Record<string, Row> {
    void group; // (every group's: the agent layer reads its own among them)
    const s = this.d.read();
    const out: Record<string, Row> = {};
    for (const i of s.items.values()) {
      const f = filedIn(s, i.item);
      if (f !== null) out[i.item] = { folder: pathOf(s, f) };
    }
    return out;
  }

  /** actors.ts's `placeNew` -> {group, then: the folder's id, or null}; a subagent's, `placeSubagent` -> {group,
   * then: {folder, subagent: true}, lead?: {folder}}: its refusal (FolderError) Refused, in its words. */
  async place(asker: string, place: string | null, group: string | null, subagent = false): Promise<Row> {
    try {
      if (!subagent) {
        const got = await this.d.actors.placeNew(asker, place, group);
        return { group: got.group, then: got.folder };
      }
      const got = await this.d.actors.placeSubagent(asker, place, group);
      return {
        group: got.group,
        then: { folder: got.folder, subagent: true },
        ...(got.lead ? { lead: got.lead } : {}),
      };
    } catch (err) {
      if (err instanceof FolderError) throw new Refused(err.message);
      throw err;
    }
  }

  /** actors.ts's `fileNew`, in the folder `then` -> {saved, folder}; a subagent's (`then` {folder, subagent}),
   * `fileSubagent`, then its executor opened where its starter's is (one that does not open said: it runs its own
   * tools then). */
  async placed(asker: string, agent: string, group: string, then: unknown): Promise<Row | null> {
    const sub = then !== null && typeof then === "object" && (then as Row).subagent === true ? (then as Row) : null;
    if (sub === null && (typeof then !== "number" || !Number.isInteger(then))) return null;
    try {
      if (sub === null) return await this.d.actors.fileNew(asker, group, then as number, agent);
      const fid = typeof sub.folder === "number" && Number.isInteger(sub.folder) ? sub.folder : null;
      const shown = await this.d.actors.fileSubagent(asker, group, fid, agent).catch((err: unknown) => err);
      try {
        await this.d.subagentExecutor?.(asker, agent); // (its filing refused: its executor all the same)
      } catch (err) {
        process.stderr.write(`platform: ${agent}: its executor did not open: ${(err as Error)?.message ?? err}\n`);
      }
      if (shown instanceof Error) throw shown;
      return shown as Row;
    } catch (err) {
      if (err instanceof FolderError) throw new Refused(err.message);
      throw err;
    }
  }

  /** The apps the reader opens and agents use: every app found but those in a system slot (a first party app's
   * `[panel] slot`), which the page shows itself. */
  private offered(): Map<string, Manifest> {
    const out = new Map<string, Manifest>();
    for (const [name, m] of this.d.installed.found().apps)
      if (!((SYSTEM_SLOTS as readonly string[]).includes(m.slot) && this.d.installed.firstParty(m))) out.set(name, m);
    return out;
  }

  appAgents(): Record<string, Row> {
    const found = this.d.installed.found().apps;
    const out: Record<string, Row> = {};
    for (const [agent, [app]] of this.d.own.every()) {
      const m = found.get(app);
      if (m) out[agent] = { name: app, label: m.label };
    }
    return out;
  }

  apps(): Record<string, Row> {
    const out: Record<string, Row> = {};
    for (const [name, m] of [...this.offered()].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0)))
      out[name] = { name, label: m.label, starts_agent: !!m.agent.offered, about: m.description || "" };
    return out;
  }

  /** An instance of the host's, as the agent layer reads it. (step 25) One agent's own window -- its executor, opened
   * for it alone -- is that agent's, not its group's only one: its agent is among its own agents, so a move takes them
   * together (groups.py's `_own`), wherever its agent goes, never folded into the other group's. */
  private instance(i: Instance): AppInstance {
    const m = this.d.host()?.app(i.app) ?? null;
    const own = this.d.own.ofInstance(i.id);
    return {
      id: i.id,
      app: i.app,
      title: i.name || i.title || "",
      directory: i.folder,
      shown: this.d.access.shown(i),
      used_by: m !== null ? (WHO[m.access] ?? m.access) : "?",
      one_per_group: m !== null && m.instances !== "many" && !i.agent,
      own_agents: i.agent && !own.includes(i.agent) ? [...own, i.agent] : own,
    };
  }

  async appInstances(group: string): Promise<AppInstance[]> {
    const host = this.d.host();
    if (!host) return [];
    return (await host.instancesOf(group)).map((i) => this.instance(i));
  }

  /** The link to instance `i`'s pane (`ag://<app>?instance=<id>`), for an agent to point the user to it: an app with a
   * panel's; else null. */
  paneLink(i: { id: string; app: string }): string | null {
    return this.d.host()?.app(i.app)?.panel ? paneHref(i.app, i.id) : null;
  }

  /** The group's open instances held now, as the agent layer reads them (platform_ls's: no read). */
  heldInstances(group: string): AppInstance[] {
    const host = this.d.host();
    return host ? host.heldOf(group).map(([i]) => this.instance(i)) : [];
  }

  // -- told

  async groupsChanged(change: Row): Promise<void> {
    this.changesTold += 1; // before any record of the platform's moves
    try {
      if (change.tag === "group_made") {
        if (change.title && change.title !== change.group)
          this.d.titles.give(String(change.group), String(change.title));
      } else if (change.tag === "agents_moved") await this.moved(change);
      else if (change.tag === "group_merged") await this.merged(change);
    } catch (err) {
      if ((err as Error)?.name === "AppError") throw new Refused((err as Error).message);
      throw err;
    }
  }

  async agentDiscarded(group: string, agent: string): Promise<void> {
    await this.executorOpening?.(agent);
    this.d.store.told((db) => this.d.store.discardActor(db, group, agent));
    this.d.own.forget?.(agent);
    const host = this.d.host();
    if (!host) return;
    for (const instance of await host.instancesOf(group))
      if (instance.agent === agent) {
        await host.closeInstance(group, instance.id, "discarded"); // (its own executor: no one else's)
        this.d.links.closed(group, instance.id);
      } else if (host.agentsOf(instance.id).includes(agent)) await host.detach(group, instance.id, agent, "discarded");
  }

  private async moved(change: Row): Promise<void> {
    const host = this.d.host();
    const source = String(change.source);
    const group = String(change.group);
    const agents = ((change.agents ?? []) as string[]).map(String);
    const apps = ((change.apps ?? []) as string[]).map(String);
    const replaced = (change.replaced ?? {}) as Record<string, string>;
    const items = ((change.items ?? []) as string[]).map(String);
    const users = new Map<string, string[]>();
    if (host) {
      await this.letGo(host, source, agents, [...apps, ...Object.keys(replaced)]);
      for (const i of Object.keys(replaced)) users.set(i, await this.close(host, source, i, agents));
    }
    if (items.length) this.d.store.told((db) => this.d.store.moveActors(db, source, group, items));
    if (host) await this.regroup(host, source, group, apps);
    for (const [closed, who] of users) await this.join(host as Host, group, replaced[closed], who, closed);
  }

  private async merged(change: Row): Promise<void> {
    const host = this.d.host();
    const source = String(change.source);
    const group = String(change.group);
    const agents = ((change.agents ?? []) as string[]).map(String);
    const apps = ((change.apps ?? []) as string[]).map(String);
    const replaced = (change.replaced ?? {}) as Record<string, string>;
    const users = new Map<string, string[]>();
    if (host) for (const i of Object.keys(replaced)) users.set(i, await this.close(host, source, i, agents));
    this.d.store.told((db) => this.d.store.mergeGroup(db, source, group));
    if (host) await this.regroup(host, source, group, apps);
    for (const [closed, who] of users) await this.join(host as Host, group, replaced[closed], who, closed);
    if (!host) return;
    const title = this.d.titles.stored()[source] || source; // (its title dropped with its rows)
    for (const instance of [...apps, ...Object.keys(replaced)]) {
      // what each app keeps for the group: carried into `group`'s
      const kept = await host.instance(group, replaced[instance] ?? instance);
      await host.folded(source, kept, title);
    }
  }

  /** The attachments a move from `group` leaves across groups dropped, before the apps move: the agents `moving` from
   * the instances that stay, the agents that stay from the instances `movedApps` (closed ones among them). */
  private async letGo(host: Host, group: string, moving: string[], movedApps: string[]): Promise<void> {
    const gone = new Set(moving);
    const going = new Set(movedApps);
    for (const instance of await host.instancesOf(group)) {
      const stays = !going.has(instance.id);
      for (const channel of host.agentsOf(instance.id))
        if (gone.has(channel) === stays) await host.detach(group, instance.id, channel, "group");
    }
  }

  /** The instances moved from `group` to `to` (the host's `regroup`) -- their rows, and their tasks', `to`'s already
   * (module doc). One closed meanwhile has nothing to move: out of its task, `to`'s now (task_links.ts's `closed`), the
   * rest moved all the same. */
  private async regroup(host: Host, group: string, to: string, instances: string[]): Promise<void> {
    for (const instance of instances) {
      try {
        await host.regroup(group, instance, to);
      } catch (err) {
        if ((err as Error)?.name !== "AppError" || host.held(instance) !== undefined) throw err;
        this.d.links.closed(to, instance);
      }
    }
  }

  /** The instance closed, the group it goes to having its app's one, and out of its task -- before the moving agents'
   * rows move -> the agents that will use the other one: those of `moving` that used it, and its own agents among
   * them. */
  private async close(host: Host, group: string, instanceId: string, moving: string[]): Promise<string[]> {
    const instance = await host.instance(group, instanceId);
    const gone = new Set(moving);
    const users = [
      ...new Set([
        ...host.agentsOf(instance.id).filter((c) => gone.has(c)),
        ...this.d.own.ofInstance(instanceId).filter((c) => gone.has(c)),
      ]),
    ].sort();
    await host.closeInstance(group, instanceId, "group");
    this.d.links.closed(group, instanceId);
    return users;
  }

  /** The agents of an instance closed for `group`'s own one (`close`) attached to it, in its task as an agent attached
   * to an app is (task_links.ts's `link`) -- their rows `group`'s by then; the closed one's own agents its own from now
   * on (as the host would open the closed one again for them at its next start). */
  private async join(host: Host, group: string, instanceId: string, agents: string[], closed: string): Promise<void> {
    const kept = await host.instance(group, instanceId);
    for (const channel of agents)
      if ((this.d.own.of(channel) ?? ["", ""])[1] === closed) this.d.own.put?.(channel, kept.app, kept.id);
    for (const channel of agents) {
      await this.d.links.link(group, instanceId, channel);
      await host.attach(group, instanceId, channel, "group");
    }
  }

  /** The calls back it answers, registered with connections/services/. */
  register(callbacks: Callbacks): void {
    callbacks.answer("application", {
      group_titles: () => this.d.titles.stored(),
      give_title: (a) => {
        this.d.titles.give(String(a.group), String(a.title ?? ""));
        return null;
      },
      tasks: (a) => this.d.tasks.of(String(a.group)),
      marks: (a) => this.marks(String(a.group)),
      place: (a) =>
        this.place(String(a.asker), (a.place as string) ?? null, (a.group as string) ?? null, a.subagent === true),
      placed: (a) => this.placed(String(a.asker), String(a.agent), String(a.group), a.then),
      runs_apps: () => true,
      apps: () => this.apps(),
      app_agents: () => this.appAgents(),
      app_instances: (a) => this.appInstances(String(a.group)),
      groups_changed: async (a) => {
        await this.groupsChanged(a.change as Row);
        return null;
      },
      agent_discarded: async (a) => {
        await this.agentDiscarded(String(a.group), String(a.agent));
        return null;
      },
      agent_closed: (a) => {
        void this.d.closed?.(String(a.agent))?.catch(() => {}); // (module doc: not awaited)
        return null;
      },
    });
  }
}

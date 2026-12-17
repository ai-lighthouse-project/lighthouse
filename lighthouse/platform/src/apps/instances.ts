// The apps' instances and the agents attached to them (application_layer/server/app_host.py's instances, attachments
// and records; home_instances.py): where each instance is -- opened, named, moved to another group, closed -- and who
// is attached, relationships/' own; what runs for an instance and what is written of it, apps/' (AppsHost, step 15.5:
// its backend's open, close, sleep, folded; its panels told; the host's records written in order).
//
// What it keeps, as the host's records of the group an instance is in (written through apps/' `record`):
//
//     app_opened    {instance}: the instance (its id, folder, title, data; step 25: `agent`, the one agent's whose own
//                   it is), no channel -- its group's
//     app_named     {name, by}: what the user called it ("": its own title again) -- the page shows it over its title
//     app_regrouped {group, was}: it moved to another group with its task's or folder's actors (groups.ts): listed,
//                   reached and heard there from then on, as if opened there
//     app_machine   {machine, was, by}: (step 23) it runs on another machine from now on -- its backend there; its
//                   `app_opened` says the machine it opened on (none: the home's, `local`)
//     app_closed    {}
//     app_attached  {by}: in the agent's channel
//     app_detached  {by}
//
// A group's are read once, the first time it is asked about (`load`: AgentAPI's `app_events` of those kinds, in
// order), and kept in memory after; what is done is kept in memory at once and written behind (apps/' writer: a read
// waits for what was handed it before -- `flush`). An instance of an app no longer found waits for it, unless an app
// whose manifest `replaces` it takes it over (`takenOver`).
//
// AN APP ON ITS OWN (step 31, provisional: DESIGN.md): an instance opened outside every group -- one of an app with no
// agent of its own (the list head's "+") -- is in a group of one of its own, `self:app:<its id>` (ALONE_APP): a group
// of one's name, as an actor on its own's `self:<channel>`, in no group of the home's, no agent in it. Its records are
// a group's (the home's one database: a group of one is only there), written under the group the agent layer runs it
// under (AgentAPI's `runs_under`: none recorded for it, the home's first), read back with every other group's; the home
// read lists it as a group of one with no agents (overview.ts's `appsAlone`). One of an app with an agent of its own is
// in that agent's group of one instead (own_agents.ts's startWithAgent, `alone`).
//
// (Step 43, I5b) WHOSE an instance is, with several Lighthouse instances of one server (lighthouses.ts): the one that opened
// it, recorded with its `app_opened` (`lighthouse`; a home's own, in its row's JSON) -- one of before, the first
// instance's. Only the owner opens, closes, sleeps and folds it (its backend's), so another asks the owner (`close`,
// `sleep`, `folded`: refused plainly while it is not running); a record alone -- a name, a move to another group -- any
// instance writes, and each follows the others' (`follow`: the records written after the newest it read, every FOLLOW
// s, only while the server has several instances), the last written the one every page shows. A home's own instances
// are each Lighthouse instance's own: the others' rows are not held. One of another instance at a folder of this machine is
// the group's open one there (`open`), as it would be here.
//
// The HOME's own instances (group ""): an instance of an app that comes with Lighthouse (first party: Settings, the
// slots' apps) in no group -- opened, kept and closed as a group's are, but kept in lighthouse.db's `home_instances`, not
// in a group's records: a group's merge, move or discard never reaches it, and a home with no group has it. Table
// `home_instances`, one row per instance open: {id, app, instance (its JSON, as listed), at}. No agent is attached to
// one, no event of its kept.
import { AsyncLocalStorage } from "node:async_hooks";
import crypto from "node:crypto";
import { ALONE_APP, type AppInstances } from "../interfaces/apps.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import type { AppSeen, AppsHost, Instance, InstanceHooks } from "../interfaces/relationships.ts";
import type { Manifest } from "@lighthouse/protocol";
import { AppError } from "../interfaces/dispatch.ts";
import { folderOf, homeStored, instanceDict, instanceKey, instanceOf, LOCAL, movedTo } from "./instance_keys.ts";
import { moveInstance, Serial, viewOf } from "./instance_moves.ts";
import { retitler } from "./instance_titles.ts";
import { cut, oneLine } from "../shared/text.ts";
import { isoNow } from "../shared/clock.ts";
import type { Store } from "../shared/store.ts";
import { There, type Followed, type Owned } from "./instances_there.ts";
import type { Lighthouse, Lighthouses } from "./lighthouses.ts";
import type { Newer } from "./apps_there.ts";

export const HOME = ""; // the group of an instance of the home's own
export const NAME_CHARS = 120; // the longest name the user gives an instance
export const LOADED = [
  "app_opened",
  "app_named",
  "app_regrouped",
  "app_closed",
  "app_attached",
  "app_detached",
  "app_machine",
];

const OWNER = "apps";
const SCHEMA = `CREATE TABLE IF NOT EXISTS home_instances (
    id       TEXT PRIMARY KEY,
    app      TEXT NOT NULL,
    instance TEXT NOT NULL,
    at       TEXT NOT NULL
)`;
const SYSTEM_SLOTS = ["side", "overlay", "corner", "new_tab", "agent"];

/** the groups whose read's follow-up runs now (`load`) */
const READING = new AsyncLocalStorage<Set<string>>();

export { folderOf, gitDir, instanceDict, instanceKey, instanceOf } from "./instance_keys.ts";

export type Hooks = InstanceHooks;

export class Instances implements AppInstances {
  /** each open instance held, by its id */
  readonly byId = new Map<string, Instance>();
  readonly attached = new Map<string, Set<string>>();
  /** Closed IDs must stay closed even while their legacy agents still refer to them. */
  readonly closedIds = new Set<string>();
  /** (1.23) each instance's moves to another machine (instance_moves.ts), and its moves and closes, run in turn */
  readonly moves = new Map<string, number>();
  readonly serial = new Serial();
  private loaded = new Set<string>();
  private loading = new Map<string, Promise<void>>();
  /** (I5b) whose each instance is, with several Lighthouse instances of the server (instances_there.ts) */
  readonly there: There;
  /** the host's record kinds read (There's) */
  readonly kinds = LOADED;
  private store: Store;
  private agents: { calls: AgentCalls };
  apps: AppsHost;
  hooks: Hooks;

  constructor(store: Store, agents: { calls: AgentCalls }, apps: AppsHost, hooks: Hooks) {
    this.store = store;
    this.agents = agents;
    this.apps = apps;
    this.hooks = hooks;
    store.declare({ name: "home_instances", owner: OWNER, statements: [SCHEMA] }); // (in no group)
    this.there = new There(this);
    this.there.serveOwn();
  }

  /** (I5b) The Lighthouse instances, where several share the server (none: every instance this one's). */
  private get lighthouses(): Lighthouses | null {
    return (this.apps as Owned).lighthouses ?? null;
  }

  /** (I5b) Whether app instance `id` is another Lighthouse instance's -> that instance; null: this one's. */
  elsewhere(id: string) {
    return this.there.elsewhere(id);
  }

  /** (2026-12-15) The other Lighthouse instances that host app `name`, where this one does not (apps_there.ts). */
  hostedBy(name: string): Lighthouse[] {
    return this.lighthouses?.apps?.hostedBy(name) ?? [];
  }

  /** (2026-12-15) The apps other Lighthouse instances host, this one not, that are not offered here (apps_there.ts). */
  newerApps(): Newer[] {
    return this.lighthouses?.apps?.newer() ?? [];
  }

  /** (I5b) The records the server's other Lighthouse instances wrote, followed (There's `follow`). */
  follow(): Promise<void> {
    return this.there.follow();
  }

  /** (There's) the agent service's calls */
  get calls() {
    return this.agents.calls;
  }

  /** (There's) the groups whose records have been read */
  loadedGroups(): string[] {
    return [...this.loaded];
  }

  // -- the Host task_links.ts and access.ts read

  async instancesOf(group: string, app: string | null = null): Promise<Instance[]> {
    await this.load(group);
    return [...this.byId.values()].filter((i) => i.gatherer === group && (app === null || i.app === app));
  }

  heldOf(group: string): [Instance, string[]][] {
    return [...this.byId.values()].filter((i) => i.gatherer === group).map((i) => [i, this.agentsOf(i.id)]);
  }

  agentsOf(id: string): string[] {
    return [...(this.attached.get(id) ?? [])].sort();
  }

  app(name: string): AppSeen | null {
    return this.apps.hosted(name)?.manifest ?? this.lighthouses?.apps?.manifest(name) ?? null; // (2026-12-15: another's)
  }

  /** An agent told of a change of the instances it may use (access.ts's `settle`): a message in its conversation from
   * the stream "Apps" and its `app_access` record beside it, both in its channel -- apps/' writes (its `tellAgent`). */
  async tellAgent(group: string, channel: string, text: string, record: Record<string, unknown>): Promise<void> {
    await this.apps.tellAgent?.(group, channel, text, record);
  }

  /** every open instance of the groups read so far */
  all(): Instance[] {
    return [...this.byId.values()];
  }

  /** the instance open now by its id, wherever its group is (null: none) */
  get(id: string): Instance | null {
    return this.byId.get(id) ?? null;
  }

  held(id: string): Instance | undefined {
    return this.byId.get(id);
  }

  /** {instance id: its group now} of the open instances held */
  groups(): Map<string, string> {
    return new Map([...this.byId].map(([id, i]) => [id, i.gatherer]));
  }

  /** The group's instance `id` (of `app`), its records read first; AppError 404 for none. */
  async instance(group: string, id: string, app: string | null = null): Promise<Instance> {
    await this.load(group);
    const i = this.byId.get(id);
    if (!i || i.gatherer !== group || (app !== null && i.app !== app))
      throw new AppError(`${id}: no such instance${app ? " of " + app : ""} in ${group}`, 404);
    return i;
  }

  /** (AppPlaces') find: the same */
  find(group: string, id: string, app?: string): Promise<Instance> {
    return this.instance(group, id, app ?? null);
  }

  /** The app found by its name: AppError 404 for none. */
  hosted(name: string) {
    const h = this.apps.hosted(name);
    if (!h) throw new AppError(`${name}: no such app`, 404);
    return h;
  }

  /** Whether an app comes with Lighthouse, opened by the page's own controls. */
  private firstParty(name: string): boolean {
    return this.firstPartyOf(name);
  }

  /** (set by main.ts: the installer's word) */
  firstPartyOf: (name: string) => boolean = () => false;

  /** The app's instance for `group` and `folder`, as its manifest's `instances` says: the open one where there is one
   * to be (one per group, folder or checkout), else a new one, opened by its backend (when it has one) and kept
   * (`app_opened`). `agent` (step 25): one agent's own -- an executor opened for it as it started -- the open one
   * being that agent's own there, never another's or one of no one's. `id`: the new one's (openAlone's), else one made. */
  async open(
    name: string,
    group: string,
    folder: string | null = null,
    args: Record<string, unknown> = {},
    by = "user",
    machine: string | null = null,
    agent: string | null = null,
    id: string | null = null,
  ) {
    const m = this.hosted(name).manifest;
    const on = machine && machine !== LOCAL ? machine : null; // (step 23: another machine's folder, as given)
    if (group === HOME && !this.firstParty(name))
      throw new AppError(
        `${m.label}: only an app that comes with Lighthouse has an instance of the home's own (no group)`,
        403,
      );
    await this.load(group);
    const there = on ? await this.folderOn(m, on, folder) : null; // (32.4c: one that works in a folder, made there)
    const where = on ? (there?.folder ?? folder) : folderOf(folder);
    const keyOf = (f: string | null) => (on ? f : instanceKey(m.instances, f));
    if (m.instances !== "many") {
      const key = keyOf(where);
      for (const i of [...this.byId.values()].filter((x) => x.app === name && x.gatherer === group))
        if (
          (i.machine ?? LOCAL) === (on ?? LOCAL) &&
          keyOf(i.folder) === key &&
          (i.agent ?? null) === (agent || null) &&
          this.there.here(i)
        )
          return i;
    }
    let made: Instance = {
      id: id ?? crypto.randomBytes(8).toString("hex"),
      app: name,
      gatherer: group,
      folder: where,
      title: "",
      data: {},
      name: "",
      ...(on ? { machine: on } : {}),
      ...(agent ? { agent } : {}),
    };
    this.lighthouses?.owned(made.id, this.lighthouses.recorded()); // (I5b: this instance's, before its backend opens it)
    if (this.apps.hasBackend(name)) {
      const got = await this.apps.opened(made, { ...args });
      made = { ...made, title: got.title, data: { ...got.data } }; // the app's title and data; the rest the host's
    }
    this.byId.set(made.id, made);
    if (!this.attached.has(made.id)) this.attached.set(made.id, new Set());
    this.record(made, "app_opened", {
      instance: instanceDict(made),
      by,
      ...(there?.made ? { made: there.folder } : {}),
    });
    this.ring(made);
    if (m.agents?.length && group !== HOME) await this.apps.declareAgents?.(made, m); // (1.17: its [[agents]], its own)
    return made;
  }

  /** (step 31, provisional) An app on its own (module doc): a new instance of `name` at `folder`, in a group of one of
   * its own -- `self:app:<its id>`, never a group of the home's, nor another's open one. */
  async openAlone(
    name: string,
    folder: string | null = null,
    args: Record<string, unknown> = {},
    by = "user",
    machine: string | null = null,
  ): Promise<Instance> {
    const id = crypto.randomBytes(8).toString("hex");
    return this.open(name, ALONE_APP + id, folder, args, by, machine, null, id);
  }

  /** An instance the app had before it was an app here -- its actor's stored role -- kept as one whose id is that key,
   * the actor attached. If the instance already exists, only the attachment is made. A closed instance stays closed. */
  async adopt(name: string, group: string, id: string, folder: string | null, channel: string): Promise<Instance> {
    await this.load(group);
    let i = this.byId.get(id);
    if (!i) {
      if (this.closedIds.has(id)) throw new AppError(`${id}: the instance is closed`, 404);
      if (!/^[0-9a-f]{16}$/.test(id || "")) throw new AppError(`'${id}': not an instance's id`);
      this.hosted(name);
      let made: Instance = { id, app: name, gatherer: group, folder: folderOf(folder), title: "", data: {}, name: "" };
      this.lighthouses?.owned(made.id, this.lighthouses.recorded()); // (I5b: this Lighthouse instance's)
      if (this.apps.hasBackend(name)) {
        const got = await this.apps.opened(made, { adopted: true });
        made = { ...made, title: got.title, data: { ...got.data } };
      }
      this.byId.set(made.id, made);
      if (!this.attached.has(made.id)) this.attached.set(made.id, new Set());
      this.record(made, "app_opened", { instance: instanceDict(made), by: "adopted" });
      i = made;
    } else if (i.app !== name || i.gatherer !== group)
      throw new AppError(`${id}: an instance of ${i.app} in ${i.gatherer}`, 409);
    if (channel) await this.attach(group, i.id, channel, "adopted");
    return i;
  }

  /** The instance closed -- by the user (`by`), its app itself, its group's merge: its backend told, its agents
   * detached; and the pages told at once. */
  closeInstance = (group: string, id: string, by = "user"): Promise<void> =>
    this.serial.run(id, () => this.closing(group, id, by)); // (1.23: after a move under way, never during it)
  private async closing(group: string, id: string, by: string): Promise<void> {
    const i = await this.instance(group, id);
    const there = this.elsewhere(i.id);
    if (there && !this.lighthouses?.removed(there.id)) {
      await this.there.askOwner(i, "app.close", { by }); // (I5b: the owner's to close; its record followed here)
      this.there.forget(i);
      return;
    }
    // (step 45) its owner removed from the server: closed here, as a record alone -- no backend of it runs anywhere,
    // and its own agents are the removed owner's (closed or discarded as agents)
    if (there) this.there.forget(i);
    else await this.apps.closed(i, by);
    if (!there && by !== "group") await this.apps.messenger?.closeOwn(i); // (step 44: its own agents gone with it)
    this.closedIds.add(i.id);
    this.byId.delete(i.id);
    const channels = this.attached.get(i.id) ?? new Set<string>();
    this.attached.delete(i.id);
    for (const c of [...channels].sort()) this.record(i, "app_detached", { by }, c);
    this.record(i, "app_closed", { by });
    this.ring(i);
  }

  /** The instance called `name` by the user -- its spaces made one, NAME_CHARS at most; "": not named, its own title
   * shown again (`app_named`) -> it, renamed. Its panels told. */
  async rename(group: string, id: string, name: unknown, by = "user"): Promise<Instance> {
    let i = await this.instance(group, id);
    const text = cut(oneLine(typeof name === "string" ? name : name ? String(name) : ""), NAME_CHARS).trim();
    if (text === i.name) return i;
    i = { ...(this.byId.get(i.id) ?? i), name: text };
    this.byId.set(i.id, i);
    this.record(i, "app_named", { name: text, by });
    this.ring(i);
    return i;
  }

  /** (1.29) What instance `id` shows now, its app's word (instance_titles.ts) -> it; null: none open here. */
  retitle = retitler(this.byId, (g) => this.hooks.told(g));

  /** The instance moved from group `group` to `to`, with its task's or folder's actors (groups.ts): listed, reached
   * by its agents and heard by its group's there from now on (`app_regrouped`) -> it, moved. */
  async regroup(group: string, id: string, to: string): Promise<Instance> {
    let i = await this.instance(group, id);
    if (!to || to === group) return i;
    if (group === HOME) throw new AppError(`${id}: the home's own, in no group to move from`, 409);
    i = { ...(this.byId.get(i.id) ?? i), gatherer: to };
    this.byId.set(i.id, i);
    this.record(i, "app_regrouped", { group: to, was: group });
    this.ring(i);
    return i;
  }

  /** (32.4c, DESIGN.md "Step 32") The folder on machine `machine` of an app with a panel that works in a folder (its
   * manifest asks `docs`, or its instances are "per-folder"): the one named -- the "+" names the one an agent started
   * there would work in: shared/folders_there.ts's `lastPartOn`, the user's "same as an agent" -- resolved and made
   * there; none named: refused, saying to name one. Any other app's: as named (null: kept as given). Its making said
   * in the instance's `app_opened` (`made`). AppError (409) where it can't be made: never opened with no folder. */
  async folderOn(
    m: Manifest,
    machine: string,
    folder: string | null,
  ): Promise<{ folder: string; made: boolean } | null> {
    if (!m.panel || !(m.capabilities?.docs || m.instances === "per-folder") || !this.apps.dataThere) return null;
    if (!folder)
      throw new AppError(`${m.label} works in a folder: name one on ${machine} (a full path there, ~/...)`, 400);
    return this.apps.dataThere.folder(machine, folder, m.name);
  }

  /** (step 23) The instance run on machine `machine` from now on (`app_machine`) -> it: (1.23) at `folder` there,
   * opened there before anything changes (instance_moves.ts). The machines Files instance `i` can show. */
  toMachine = (group: string, id: string, machine: string, by = "user", folder: string | null = null, view?: string) =>
    moveInstance(this, group, id, machine, by, folder, view ?? null);
  machinesOf = (i: Instance) => this.apps.filesMachines?.(i.machine ?? LOCAL, viewOf(this, i)) ?? [];

  /** What the app keeps for the group `was` carried into `instance`'s (groups.ts's `merge`). */
  async folded(was: string, instance: Instance, title: string): Promise<void> {
    if (!this.elsewhere(instance.id)) return this.apps.folded(instance, was, title);
    try {
      await this.there.askOwner(instance, "app.folded", { was, title });
    } catch (err) {
      process.stderr.write(`platform: ${instance.app} kept nothing of ${was} (${(err as Error).message})\n`);
    }
  }

  /** The instance put to sleep (its task closed): its backend lets go of what runs for it, the instance kept open,
   * its agents attached. */
  async sleep(group: string, id: string): Promise<void> {
    const i = await this.instance(group, id);
    if (this.elsewhere(i.id)) await this.there.askOwner(i, "app.sleep", {});
    else if (this.apps.hasBackend(i.app)) await this.apps.sleep(i);
  }

  /** An agent attached to the instance: its tool calls go to it, and the app may tell it what it does. Kept and its
   * panels told at once; its backend told after. */
  async attach(group: string, id: string, channel: string, by = "user"): Promise<void> {
    const i = await this.instance(group, id);
    if (!channel) throw new AppError("attach: which agent (its channel)?");
    if (group === HOME) throw new AppError(`${id}: the home's own -- no agent is attached to it`, 409);
    if (!(await this.hooks.attachable(group, channel)))
      throw new AppError(`${channel} is the coordinator agent, which can use every app without being attached`, 403);
    const mine = this.attached.get(i.id) ?? new Set<string>();
    this.attached.set(i.id, mine);
    if (mine.has(channel)) return;
    mine.add(channel);
    this.record(i, "app_attached", { by }, channel);
    this.ring(i); // its panels told first; then its backend, after
    if (this.apps.hasBackend(i.app)) this.apps.tellBackend(i, channel, true);
  }

  async detach(group: string, id: string, channel: string, by = "user"): Promise<void> {
    const i = await this.instance(group, id);
    const mine = this.attached.get(i.id);
    if (!mine || !mine.has(channel)) return;
    mine.delete(channel);
    this.record(i, "app_detached", { by }, channel);
    this.apps.tellBackend(i, channel, false);
    this.ring(i);
  }

  /** The instances an agent is attached to. */
  async attachedTo(group: string, channel: string): Promise<Instance[]> {
    await this.load(group);
    return [...this.attached]
      .filter(([i, cs]) => cs.has(channel) && this.byId.get(i)?.gatherer === group)
      .map(([i]) => this.byId.get(i) as Instance);
  }

  /** The app the instance is now, once its group is read (another, if an app took it over); null, none open. */
  async moved(group: string, id: string): Promise<string | null> {
    await this.load(group);
    return this.byId.get(id)?.app ?? null;
  }

  /** The instance's word -- its name, its agents -- told its pages' panels at once, and the home read again for its
   * streams. */
  ring(instance: Instance, also: Record<string, unknown> = {}): void {
    const now = this.byId.get(instance.id) ?? instance;
    this.apps.tell(instance, { ag: "instance", attached: this.agentsOf(instance.id), name: now.name, ...also });
    try {
      this.hooks.told(now.gatherer);
    } catch {
      // the home has it with its record's write all the same
    }
  }

  // -- the host's records

  record(instance: Instance, kind: string, payload: Record<string, unknown>, channel: string | null = null) {
    if (instance.gatherer === HOME) return this.recordHome(instance, kind); // the home's own: kept in lighthouse.db
    const owner = kind === "app_opened" ? (this.lighthouses?.owners.get(instance.id) ?? null) : null;
    this.apps.record(instance, kind, owner ? { ...payload, lighthouse: owner } : payload, channel); // (I5b: whose)
  }

  /** An instance of the home's own kept as it opens, is named or moves (with its moves), forgotten as it closes;
   * nothing else of it is kept. A failure is said, never the change's. */
  private recordHome(instance: Instance, kind: string): void {
    try {
      if (kind === "app_opened" || kind === "app_named" || kind === "app_machine") {
        const now = this.byId.get(instance.id) ?? instance;
        const owner = this.lighthouses?.owners.get(now.id); // (I5b: whose -- `open` said, as it opened it)
        const kept = { ...instanceDict(now), ...(owner ? { lighthouse: owner } : {}), moves: this.moves.get(now.id) ?? 0 };
        this.store.transaction(OWNER, ["home_instances"], (db) =>
          db
            .prepare(
              "INSERT INTO home_instances (id, app, instance, at) VALUES (?, ?, ?, ?) " +
                "ON CONFLICT (id) DO UPDATE SET instance = excluded.instance",
            )
            .run(String(now.id), String(now.app), JSON.stringify(kept), isoNow()),
        );
      } else if (kind === "app_closed")
        this.store.transaction(OWNER, ["home_instances"], (db) =>
          db.prepare("DELETE FROM home_instances WHERE id = ?").run(instance.id),
        );
    } catch (err) {
      process.stderr.write(`platform: the home's own ${instance.app} not kept (${(err as Error).message})\n`);
    }
  }

  /** Each group's records read, once (`load`), the home's streams told of each group whose open instances the read
   * brought. One group's trouble is not the others'. */
  async loadGroups(groups: readonly string[]): Promise<void> {
    const before = this.groups();
    for (const g of groups)
      try {
        await this.load(g);
      } catch (err) {
        process.stderr.write(`platform: ${g}'s apps not read now: ${(err as Error).message}\n`);
      }
    const brought = new Set([...this.groups()].filter(([i, g]) => before.get(i) !== g).map(([, g]) => g));
    for (const g of [...brought].sort())
      try {
        this.hooks.told(g);
      } catch {
        // the home has them at its next read all the same
      }
  }

  /** (AppPlaces') load: the same */
  loadAll(groups: readonly string[]): Promise<void> {
    return this.loadGroups(groups);
  }

  /** The group's apps' records read, once: its open instances and their agents. What was handed apps/' writer is
   * written first: what is read is added to what is held -- a detach or a close not yet written would come back. The
   * home's own: those kept in lighthouse.db, of apps found now. */
  load(group: string): Promise<void> {
    if (this.loaded.has(group)) {
      // what follows a group's read (`loaded`: task_links.ts's onLoad) reads it again, as the Python host's did: at
      // once, its instances held by then; any other caller waits for the read and what follows it
      if (READING.getStore()?.has(group)) return Promise.resolve();
      return this.loading.get(group) ?? Promise.resolve();
    }
    this.loaded.add(group);
    const reading = this.read(group);
    this.loading.set(group, reading);
    return reading;
  }

  private async read(group: string): Promise<void> {
    if (group === HOME) {
      let kept: Record<string, unknown>[] = [];
      await this.lighthouses?.waitReady(); // (I5b: whose each is, known first)
      try {
        kept = homeStored(this.store);
      } catch (err) {
        process.stderr.write(`platform: the home's own instances not read (${(err as Error).message})\n`);
      }
      for (const d of kept) {
        let inst: Instance;
        try {
          inst = instanceOf(d);
        } catch {
          continue;
        }
        if (this.lighthouses && !this.lighthouses.mine(d.lighthouse as string | undefined)) continue; // (I5b: another's own)
        this.lighthouses?.owned(inst.id, d.lighthouse);
        if (this.apps.hosted(inst.app) && inst.gatherer === HOME) {
          if (typeof d.moves === "number" && d.moves > 0) this.moves.set(inst.id, d.moves); // (1.23: its moves, kept)
          if (!this.byId.has(inst.id)) this.byId.set(inst.id, inst);
          if (!this.attached.has(inst.id)) this.attached.set(inst.id, new Set());
        }
      }
      return;
    }
    await this.apps.flush();
    await this.lighthouses?.waitReady(); // (I5b: whose each is, known first)
    const opened = new Map<string, Instance>();
    const attached = new Map<string, Set<string>>();
    const events = (await this.agents.calls.call("app_events", { group, types: LOADED, after: 0 })) as Followed[];
    for (const e of events) {
      this.there.seen(e.row);
      const p = e.payload as Record<string, unknown>;
      const inst = e.properties?.instance as string | undefined;
      if (!p || typeof p !== "object" || Array.isArray(p) || !inst) continue;
      const channel = e.properties?.channel as string | undefined;
      if (e.type === "app_opened" && p.instance && typeof p.instance === "object") {
        // Older startups could adopt a previously closed instance again.
        if (p.by === "adopted" && this.closedIds.has(inst)) continue;
        try {
          opened.set(inst, instanceOf(p.instance as Record<string, unknown>));
        } catch {
          continue;
        }
        this.lighthouses?.owned(inst, p.lighthouse);
        if (!attached.has(inst)) attached.set(inst, new Set());
      } else if (e.type === "app_named" && opened.has(inst))
        opened.set(inst, { ...(opened.get(inst) as Instance), name: String(p.name || "") });
      else if (e.type === "app_regrouped" && opened.has(inst) && p.group)
        opened.set(inst, { ...(opened.get(inst) as Instance), gatherer: String(p.group) });
      else if (e.type === "app_machine" && opened.has(inst) && typeof p.machine === "string") {
        opened.set(inst, movedTo(opened.get(inst) as Instance, p));
        this.moves.set(inst, typeof p.moves === "number" ? p.moves : (this.moves.get(inst) ?? 0) + 1);
      } else if (e.type === "app_closed") {
        this.closedIds.add(inst);
        opened.delete(inst);
        attached.delete(inst);
      } else if (e.type === "app_attached" && opened.has(inst) && channel) {
        if (!attached.has(inst)) attached.set(inst, new Set());
        (attached.get(inst) as Set<string>).add(channel);
      } else if (e.type === "app_detached" && channel) attached.get(inst)?.delete(channel);
    }
    for (const [i, inst] of opened)
      // an app no longer found: another that replaces it takes its instance, if one wants -- (I5b) its owner's to
      if (!this.apps.hosted(inst.app) && !this.elsewhere(i)) opened.set(i, (await this.takenOver(inst)) ?? inst);
    for (const [i, inst] of opened)
      if (this.apps.hosted(inst.app) || (this.elsewhere(i) && this.lighthouses?.apps?.manifest(inst.app))) {
        // an app no longer found: its instances wait for it -- (2026-12-15) but another instance's of an app it hosts
        // and this one does not, held as any of its (apps_there.ts): asked of it, never run here
        if (!this.byId.has(i)) this.byId.set(i, inst);
        const mine = this.attached.get(i) ?? new Set<string>();
        for (const c of attached.get(i) ?? []) mine.add(c);
        this.attached.set(i, mine);
      }
    try {
      const within = new Set([...(READING.getStore() ?? []), group]);
      await READING.run(within, () => this.hooks.loaded(group));
    } catch {
      // what is told of it is not what reads it
    }
  }

  /** An instance of an app no longer found, taken over by an app whose manifest `replaces` that app: the one whose
   * backend wants it most (ties, by name), as its own -- the same id, so its agents stay attached and its task, its
   * name and its group are kept -- opened again by it (args {"replaced": the app it was}) and kept so (`app_opened`,
   * by "replaced"). null: no app takes it. */
  private async takenOver(inst: Instance): Promise<Instance | null> {
    const heirs = [...this.apps.apps()]
      .filter(([, h]) => (h.manifest.replaces ?? []).includes(inst.app))
      .map(([n]) => n)
      .sort();
    let best: string | null = null;
    let most = 0;
    for (const n of heirs) {
      let want: number;
      try {
        want = Math.trunc(Number(await this.apps.takesOver(n, { ...inst, app: n })) || 0);
      } catch {
        continue;
      }
      if (want > most) [best, most] = [n, want];
    }
    if (best === null) return null;
    let got: { title: string; data: Record<string, unknown> };
    try {
      got = await this.apps.opened({ ...inst, app: best }, { replaced: inst.app });
    } catch {
      return null; // one it can't open waits, as its app's would
    }
    const made = { ...inst, app: best, title: got.title, data: { ...got.data } };
    this.record(made, "app_opened", { instance: instanceDict(made), by: "replaced", was: inst.app });
    return made;
  }

  /** Whether an app draws a place of the screen's own (a first party app's `[panel] slot`). */
  /** folderOf, for the callers that open an instance at a folder given */
  folder(folder: string | null | undefined): string | null {
    return folderOf(folder);
  }

  inSystemSlot(name: string): boolean {
    const m = this.apps.hosted(name)?.manifest;
    return !!m && SYSTEM_SLOTS.includes(m.slot) && this.firstParty(name);
  }
}

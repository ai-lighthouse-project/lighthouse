// What apps/ offers the other parts, and what it asks of them (DESIGN.md, step 15, section 2: apps/ runs apps -- their
// backends' processes and the protocol's end, an app's events, notices, schedules, settings, contributions, apps' own
// agents, native views; its interface `Host`: an app's backend asked, told, its panels told; events; notices). The
// shapes an app's instance, a tool's caller and its result have, as application_layer/server/app_backend.py has them.
//
// The Python server's AppHost kept the instances and their attachments beside the backends; the TypeScript platform
// splits them: where an instance is, who is attached and who may use it are relationships/' (`AppPlaces`, which apps/
// asks), what runs for it and what it writes are apps/' (`Host`, which relationships/ asks) -- main.ts hands each the
// other's.
import type { Manifest } from "@lighthouse/protocol";
import type { BackendResponse } from "./http.ts";
import type { MachineChoice } from "./machines.ts";
import type { AppsHost, Host as InstancesSeen, InstanceHooks } from "./relationships.ts";

/** The group of an instance of the home's own: no group's (app_host.py's HOME) -- an app that comes with Lighthouse alone
 * opens one; no agent is attached to it, no event of its kept. */
export const HOME_GROUP = "";
/** the start of a group of one's name (relationships/groups.ts's ALONE): an actor on its own's, `self:<channel>` */
export const ALONE = "self:";
/** (step 31, provisional: DESIGN.md) the start of the name of an app on its own's group of one -- `self:app:<its
 * instance's id>` -- in no group of the home's, no agent in it (apps/instances.ts's openAlone) */
export const ALONE_APP = `${ALONE}app:`;
/** Whether `group` is an app on its own's (ALONE_APP). */
export const isAppAlone = (group: string | null | undefined): boolean => String(group || "").startsWith(ALONE_APP);

/** One opened copy of an app (app_backend.py's Instance): `id` the host's (16 hex digits), `gatherer` the group it is
 * in now, `folder` what it works on (per-folder and per-checkout apps; null: none); `title` and `data` the app's;
 * `name` the user's ("": not named). Its JSON is itself, in this order. */
export interface Instance {
  id: string;
  app: string;
  gatherer: string;
  folder: string | null;
  title: string;
  data: Record<string, unknown>;
  name: string;
  /** (step 23) the machine it runs on -- where its backend runs: none, the home's own (`local`) */
  machine?: string;
  /** (step 25) the agent whose own it is, by its channel: an executor opened for one agent as it started, which runs
   * that agent's machine tools alone (relationships/access/serving.ts); none, no one agent's */
  agent?: string;
}

/** An instance as its JSON says it (Instance.to_dict): its machine only where it is not the home (step 23), its agent
 * only where it is one agent's own (step 25). */
export function instanceDict(i: Instance): Record<string, unknown> {
  return {
    id: i.id,
    app: i.app,
    gatherer: i.gatherer,
    folder: i.folder,
    title: i.title,
    data: i.data,
    name: i.name,
    ...(i.machine && i.machine !== "local" ? { machine: i.machine } : {}),
    ...(i.agent ? { agent: i.agent } : {}),
  };
}

/** An instance read back from its JSON (Instance.from_dict). TypeError: no id, app or gatherer. */
export function instanceOf(d: Record<string, unknown>): Instance {
  for (const k of ["id", "app", "gatherer"])
    if (typeof d[k] !== "string") throw new TypeError(`an instance's ${k}: ${String(d[k])}`);
  return {
    id: d.id as string,
    app: d.app as string,
    gatherer: d.gatherer as string,
    folder: typeof d.folder === "string" ? d.folder : null,
    title: typeof d.title === "string" ? d.title : "",
    data: d.data && typeof d.data === "object" && !Array.isArray(d.data) ? { ...(d.data as object) } : {},
    name: typeof d.name === "string" ? d.name : "",
    ...(typeof d.machine === "string" && d.machine && d.machine !== "local" ? { machine: d.machine } : {}),
    ...(typeof d.agent === "string" && d.agent ? { agent: d.agent } : {}),
  };
}

/** Who made a tool call (app_backend.py's Caller): an agent, by its channel (and its group, harness, and the folder
 * it works in), or the user through the app's panel (`channel` null; `panel`, that panel's connection's id, where it
 * says). */
export interface Caller {
  channel: string | null;
  gatherer: string | null;
  harness?: string | null;
  folder?: string | null;
  panel?: string | null;
  /** (1.14) the call's id while it is answered: what the system capability `coordinate` acts for (agents/for_apps.ts) */
  call?: string | null;
  /** (1.32) an app calling as itself (apps.call): its name and the instance of it that called, no agent */
  app?: string | null;
  app_instance?: string | null;
}

/** The agent a caller's JSON names: its `channel`, else (1.25) its `agent`; null, none (the user's). TypeError: the two
 * name different agents. */
export function callerAgent(c: Record<string, unknown>): string | null {
  const channel = typeof c.channel === "string" && c.channel ? c.channel : null;
  const agent = typeof c.agent === "string" && c.agent ? c.agent : null;
  if (channel && agent && channel !== agent) throw new TypeError(`a caller naming two agents: ${agent} and ${channel}`);
  return channel ?? agent;
}

/** A caller as its JSON says it (Caller.to_dict): `panel` and (1.14) `call` left out where it says none. The agent is
 * `agent` (1.25) and `channel`, its name before, alike (DESIGN.md, "Agent, not actor"). */
export function callerDict(c: Caller): Record<string, unknown> {
  return {
    channel: c.channel ?? null,
    agent: c.channel ?? null,
    gatherer: c.gatherer ?? null,
    harness: c.harness ?? null,
    folder: c.folder ?? null,
    ...(c.panel ? { panel: c.panel } : {}),
    ...(c.call ? { call: c.call } : {}),
    ...(c.app ? { app: c.app, app_instance: c.app_instance ?? null } : {}),
  };
}

/** A tool call's answer, as MCP's `tools/call` gives one (ToolResult.to_dict). */
export interface ToolResult {
  content: unknown[];
  isError: boolean;
}

export const toolError = (text: string): ToolResult => ({ content: [{ type: "text", text }], isError: true });

/** An event type as the host declares it to the log before its events (app_events.py's EventTypeSpec). */
export interface EventType {
  name: string;
  properties: { name: string; required: boolean; identifies: boolean }[];
}

/** What apps/ asks of relationships/ -- where instances are and who may use them (app_host.py's instances, attachments
 * and
 * `may_use`; task_links.py's and access.py's) -- handed it by main.ts. Each refusal an AppError of its status. */
export interface AppPlaces {
  /** the instance open now by its id, wherever its group is (null: none open) */
  get(id: string): Instance | null;
  /** (1.23) instance `id`'s moves to another machine so far (none: 0) */
  moves?(id: string): number;
  /** group `gatherer`'s open instance `id` (of app `app`), the group's records read first: AppError 404 else */
  find(gatherer: string, id: string, app?: string): Promise<Instance>;
  /** every open instance of the groups read so far */
  all(): Instance[];
  /** the channels of the agents attached to instance `id`, sorted */
  agentsOf(id: string): string[];
  /** (DESIGN.md step 44) the group of agent `channel` (its session's), else null: no session known */
  groupOf(channel: string): Promise<string | null>;
  /** whether `caller` (an agent of the instance's group) may use it: every way in (access.py's `may_use`) */
  mayUse(instance: Instance, caller: Caller): boolean | Promise<boolean>;
  /** the instances agent `channel` of `gatherer` is attached to */
  attachedTo(gatherer: string, channel: string): Promise<Instance[]>;
  /** each group's records read, once */
  load(groups: readonly string[]): Promise<void>;
  /** GET /api/apps?gatherer=G's own: G's open instances, the agents attached to each, its tasks */
  listed(gatherer: string): Promise<{
    instances: Instance[];
    attached: Record<string, string[]>;
    tasks: unknown;
  }>;
  /** the instance and agent `agent` in one task, if either is in none (task_links.py's `link`): whether they are.
   * `file`: (DESIGN.md 44.8) an agent the app made itself, its task made now filed in the App agents folder */
  link(gatherer: string, instance: string, agent: string, move?: boolean, file?: boolean): Promise<boolean>;
  /** (a test's alone: the control route /_test/detach, DESIGN.md step 44) agent `agent` taken back out of the instance's
   * task, detached from it (task_links.ts's `unlink`) */
  unlink(gatherer: string, instance: string, agent: string): Promise<void>;
  /** (a test's alone: /_test/untask) `items` taken out of the tasks they are in (task_links.ts's `untask`) */
  untask(gatherer: string, items: string[]): Promise<void>;
  attach(gatherer: string, instance: string, channel: string, by: string): Promise<void>;
  detach(gatherer: string, instance: string, channel: string, by: string): Promise<void>;
  /** an instance an app's actor had before it was an app here, kept with that id, the actor attached (app_host.py's
   * `adopt`) */
  adopt(app: string, gatherer: string, id: string, folder: string | null, channel: string): Promise<Instance>;
  /** the app instance `id` is now once its group is read (another, if one took it over); null: none open */
  moved(gatherer: string, id: string): Promise<string | null>;
  /** app `app`'s instance for `gatherer` and `folder`: the open one where there is one to be, else a new one, opened
   * by its backend (app_host.py's `open`); `agent` (step 25), one agent's own (an executor), kept apart from any other;
   * `machine`, the machine it runs on (none: the home's) */
  open(
    app: string,
    gatherer: string,
    folder: string | null,
    args: Record<string, unknown>,
    by: string,
    agent?: string | null,
    machine?: string | null,
  ): Promise<Instance>;
  /** (step 25) a new agent's own executor opened, in its task (relationships/' serving.ts's `openOwn`): the session
   * row's {gatherer, session_id, cwd}, and where (`machine`, none: this one; `folder`, none: the agent's) -> it; null:
   * none could be */
  ownExecutor?(
    row: Record<string, unknown>,
    where?: { machine?: string | null; folder?: string | null },
  ): Promise<Instance | null>;
  /** the instance closed (`by`): its backend told, its agents detached (app_host.py's `close_instance`) */
  close(gatherer: string, id: string, by: string): Promise<void>;
  /** (step 28) the window `id` of `gatherer` filed in its folder at the path `where` (made if new) */
  file?(gatherer: string, id: string, where: string): void;
}

/** An app as apps/ hosts it: its manifest, and why its backend failed to start (null: it did not). */
export interface HostedApp {
  manifest: Manifest;
  failed: string | null;
}

/** What apps/ offers (DESIGN.md's `Host`): the apps hosted and their backends asked and told -- what relationships/
 * asks as instances open, close, sleep, move and are attached -- the host's records written in order, the reader's
 * choices
 * of each app, each app's own agents. */
export interface Host {
  /** the app found of that name (null: none) */
  hosted(app: string): HostedApp | null;
  /** every app found, by name */
  apps(): Map<string, HostedApp>;
  /** whether the app has a backend (`[backend] command`) */
  hasBackend(app: string): boolean;
  /** a new instance opened by its backend (App.open) -> its title and data, as the app sets them; an app with no
   * backend: as made */
  opened(instance: Instance, args: Record<string, unknown>): Promise<{ title: string; data: Record<string, unknown> }>;
  /** the instance closed (by `by`): its backend told (App.close), its panels told it closed and by whom, its badges
   * taken off */
  closed(instance: Instance, by: string): Promise<void>;
  /** its backend lets go of what runs for it (App.sleep) */
  sleep(instance: Instance): Promise<void>;
  /** what the app keeps for group `was` carried into the instance's (App.folded): its failure said, never thrown */
  folded(instance: Instance, was: string, title: string): Promise<void>;
  /** an instance of an app gone that `app` replaces: how much its backend wants it (App.takes_over; 0 on failure) */
  takesOver(app: string, instance: Instance): Promise<number>;
  /** its backend told agent `channel` was attached to the instance (its backend started for it), or detached -- after,
   * in order, on the app's own queue (app_host.py's `_tell_backend`) */
  tellBackend(instance: Instance, channel: string, attached: boolean): void;
  /** `message` to every open panel of the instance (and apps.watch's followers of it) */
  tell(instance: Instance, message: unknown): void;
  /** the host's record `kind` of the instance, written behind, in order (`_record`: a home's own instance, none) */
  record(instance: Instance, kind: string, payload: Record<string, unknown>, channel?: string | null): void;
  /** everything handed to be written so far, written */
  flush(): Promise<void>;
  /** {app: its value} of every app with a choice `key` kept (app_settings.py's `chosen`) */
  chosen(key: string): Record<string, unknown>;
  /** app `name`'s choice `key` kept as `value` (null: none kept) */
  keep(name: string, key: string, value: unknown): void;
  /** whether it opens with an agent of its own (app_settings.py's `opens_with_agent`) */
  opensWithAgent(m: Manifest): boolean;
  /** each app's own agents (own_agents.py) */
  ownAgents: OwnAgents;
}

/** An app's own agents, lighthouse.db's `own_agents` (own_agents.py): the agent an app started for one of its
 * instances. */
export interface OwnAgents {
  every(): Map<string, [string, string]>;
  of(agent: string): [string, string] | null;
  ofInstance(instance: string): string[];
  put(agent: string, app: string, instance: string): void;
  repoint(instance: string, app: string, to: string): string[];
  forget(agent: string): void;
}

/** The apps' instances and the agents attached to them, as apps/instances.ts keeps them (the host's records of each
 * group): what relationships/ reads and changes of them -- `Host` and the rest it asks. Built by main.ts, given the
 * hooks relationships/ answers. */
export interface AppInstances extends InstancesSeen {
  readonly byId: Map<string, Instance>;
  readonly attached: Map<string, Set<string>>;
  apps: AppsHost;
  hooks: InstanceHooks;
  firstPartyOf: (name: string) => boolean;
  all(): Instance[];
  get(id: string): Instance | null;
  groups(): Map<string, string>;
  instance(group: string, id: string, app?: string | null): Promise<Instance>;
  find(group: string, id: string, app?: string): Promise<Instance>;
  open(
    name: string,
    group: string,
    folder?: string | null,
    args?: Record<string, unknown>,
    by?: string,
    machine?: string | null,
    agent?: string | null,
  ): Promise<Instance>;
  /** (step 31, provisional) an app on its own: a new instance in a group of one of its own, `self:app:<its id>` */
  openAlone(
    name: string,
    folder?: string | null,
    args?: Record<string, unknown>,
    by?: string,
    machine?: string | null,
  ): Promise<Instance>;
  /** (step 23) the instance run on machine `machine` from now on (`app_machine`) -- (1.23) one that works in a folder,
   * at `folder` there (none: the home folder there) */
  toMachine(
    group: string,
    id: string,
    machine: string,
    by?: string,
    folder?: string | null,
    view?: string,
  ): Promise<Instance>;
  /** (1.23) each instance's moves to another machine so far (none: 0) */
  readonly moves: ReadonlyMap<string, number>;
  /** (1.23) the machines Files instance `i` can show, this Lighthouse's own first */
  machinesOf(i: Instance): MachineChoice[];
  adopt(name: string, group: string, id: string, folder: string | null, channel: string): Promise<Instance>;
  rename(group: string, id: string, name: unknown, by?: string): Promise<Instance>;
  /** (1.29) what instance `id` shows now, said by its app: its title and a line more, kept while it runs (null: none
   * open here) */
  retitle(id: string, title: unknown, detail?: unknown): Instance | null;
  sleep(group: string, id: string): Promise<void>;
  attachedTo(group: string, channel: string): Promise<Instance[]>;
  moved(group: string, id: string): Promise<string | null>;
  loadGroups(groups: readonly string[]): Promise<void>;
  loadAll(groups: readonly string[]): Promise<void>;
  load(group: string): Promise<void>;
  folder(folder: string | null | undefined): string | null;
  inSystemSlot(name: string): boolean;
  /** (step 43, I5b) the records the server's other Lighthouse instances wrote since the newest read, applied (only while
   * there are several) */
  follow?(): Promise<void>;
  /** (I5b) the Lighthouse instance that owns the open instance `id`, where it is another: {id, name, home, up} */
  elsewhere?(id: string): { id: string; name: string; home: string; up: boolean | null; machine?: string } | null;
  /** (2026-12-15) the other Lighthouse instances that host app `name`, where this one does not: where it runs */
  hostedBy?(name: string): { name: string; machine?: string }[];
  /** (2026-12-15) the apps other Lighthouse instances host, this one not, not offered: asking a newer protocol */
  newerApps?(): { app: string; label: string; on: { name: string; machine?: string }; why: string }[];
}

/** Disk requests for the Files panel when its machine has only a supervisor connection. */
export interface RemoteFilesPanel {
  folder(machine: string, folder: string): Promise<{ folder: string; made: boolean }>;
  request(
    instance: Instance & { machine: string },
    method: string,
    route: string,
    query: Record<string, string>,
    body: Buffer,
  ): Promise<BackendResponse>;
  open(
    instance: Instance & { machine: string },
    args: Record<string, unknown>,
    show: (path: string, line: number) => void,
  ): Promise<ToolResult>;
}

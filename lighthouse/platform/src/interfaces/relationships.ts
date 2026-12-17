// What relationships/ offers the other parts (DESIGN.md, step 15, section 2: `Relationships`): the list's tree folded
// into the home (overview/, step 15.4), the tasks and titles, a coordinator agent started over a node (agents/'
// agents.coordinator, step 15.6), what is in a place of the list for an agent (agents/tools.ts's platform_ls, step 15.8)
// -- and what it asks of apps/ for an app's instance (`AppsHost`, step 15.5: apps/' Host is one).
import type { Manifest } from "@lighthouse/protocol";
import type { MachineChoice } from "./machines.ts";

type Row = Record<string, unknown>;

export interface Relationships {
  /** the agent layer's home (AgentAPI's `home_agents`) with the list's tree folded in: a new object (`nodes`,
   * `items`; each coordinator agent's `over`; each group's `changed`) */
  join(home: Row): Row;
  /** the list's tree as the home gives it: {nodes, items} (relationships/tree/nodes.ts's `listOf`) */
  listTree(): { nodes: Row[]; items: Record<string, string>; left?: Record<string, string[]> };
  /** how many changes of the folders have begun or ended: a home read whose count moved overlapped one */
  changes(): number;
  /** how many changes of groups the agent layer told of */
  changesTold(): number;
  /** {group: {tasks: [{id, name}], tasked: {item: task id}}} */
  tasks(): Record<string, { tasks: { id: number; name: string }[]; tasked: Record<string, number> }>;
  /** {group: the reader's title for it} */
  titles(): Record<string, string>;
  /** the coordinator agent over `node` ("all", "groups:<id>", "group:<name>" or a group's name, "folder:<id>"),
   * started if it has none -> its session, with the node it is over (`over`) */
  startCoordinator(node: string, cwd?: string | null, harness?: string | null): Promise<Row>;
  /** a session's row with the node its coordinator agent is over (`over`: null, its group's) */
  withOver(row: Row): Row;
  /** platform_ls: what is in one place of the list, as text an agent reads (an Error of the list's words for a place
   * not there) */
  treeText(actor: string, where?: string): Promise<string>;
}

/** An app's instance (app_backend.py's Instance; apps/' the same): its JSON is itself, in this order. */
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
  /** (step 25) the agent whose own it is (an executor opened for it as it started), by its channel; none, no one's */
  agent?: string;
  /** (1.29) a line more its app says of what it shows (a Browser's page's address): the Dock's menu's, under its
   * title, in place of its folder. Kept while it runs, never recorded: none, its folder there */
  detail?: string;
}

/** What relationships/ asks of apps/ for an instance as it opens, closes, sleeps, moves and is attached (apps/' Host,
 * step
 * 15.5): the apps hosted, their backends asked and told, the host's records written in order. */
export interface AppsHost {
  /** the app found of that name (null: none) */
  hosted(app: string): { manifest: Manifest; failed: string | null } | null;
  /** every app found, by name */
  apps(): Map<string, { manifest: Manifest; failed: string | null }>;
  /** whether the app has a backend */
  hasBackend(app: string): boolean;
  /** (27.3) its backends' folders on other machines -- (32.4c) `folder`: folder `folder` resolved and made on machine
   * `machine` (shared/folders_there.ts), its real path there and whether it was made now; AppError saying why not */
  dataThere?: {
    folder(machine: string, folder: string, app?: string): Promise<{ folder: string; made: boolean }>;
  };
  /** a new instance opened by its backend -> its title and data as the app sets them (none: as made) */
  opened(instance: Instance, args: Record<string, unknown>): Promise<{ title: string; data: Record<string, unknown> }>;
  /** the instance closed (by `by`): its backend told, its panels told it closed and by whom, its badges taken off */
  closed(instance: Instance, by: string): Promise<void>;
  /** (1.23) the instance moved to another machine: its backend where it ran (`instance` as it was) told it closed, its
   * panels and badges left as they are */
  movedFrom?(instance: Instance): Promise<void>;
  /** a line for the platform's log */
  say?(line: string): void;
  /** (1.23) the machines a Files instance shown on `current` can show, its placement `view` said on that one
   * (shared/files_machines.ts) */
  filesMachines?(current: string, view: string): MachineChoice[];
  /** (1.17, DESIGN.md step 44) a new instance's [[agents]] made for it. */
  declareAgents?(instance: Instance, manifest: Manifest): Promise<unknown>;
  /** an instance closed by the user or an agent takes its own agents with it. A merge leaves them with the other
   * group's instance. */
  messenger?: {
    closeOwn(instance: Instance): Promise<unknown>;
  };
  /** its backend lets go of what runs for it */
  sleep(instance: Instance): Promise<void>;
  /** what the app keeps for group `was` carried into the instance's: its failure said, never thrown */
  folded(instance: Instance, was: string, title: string): Promise<void>;
  /** an instance of an app gone that `app` replaces: how much its backend wants it (0 on failure) */
  takesOver(app: string, instance: Instance): Promise<number>;
  /** its backend told agent `channel` was attached to the instance, or detached -- after, in order */
  tellBackend(instance: Instance, channel: string, attached: boolean): void;
  /** `message` to every open panel of the instance */
  tell(instance: Instance, message: unknown): void;
  /** the host's record `kind` of the instance, written behind, in order (a home's own instance: none) */
  record(instance: Instance, kind: string, payload: Record<string, unknown>, channel?: string | null): void;
  /** everything handed to be written so far, written */
  flush(): Promise<void>;
  /** an agent told of a change of the instances it may use: `text`, a message in its conversation from the stream
   * "Apps", and `record` kept beside it (`app_access`), both in its channel (app_host.py's `tell_agent`) */
  tellAgent?(group: string, channel: string, text: string, record: Record<string, unknown>): Promise<void> | void;
  /** {app: its value} of every app with a choice `key` kept (app_settings.py's `chosen`) */
  chosen(key: string): Record<string, unknown>;
  /** each app's own agents (own_agents.py) */
  ownAgents: {
    every(): Map<string, [string, string]>;
    of(agent: string): [string, string] | null;
    ofInstance(instance: string): string[];
    put(agent: string, app: string, instance: string): void;
    forget(agent: string): void;
  };
}

// What relationships/ reads and does of the apps' instances (apps/instances.ts keeps them): task_links.ts and
// access.ts read them as `Host`; its hooks are what it tells relationships/ of them.

/** An app as access reads it: its manifest's `access` ("task" | "group"), `on_task`, label, name, `instances`, and
 * whether it has the [executor] role. */
export type AppSeen = Pick<Manifest, "name" | "label" | "access" | "on_task" | "instances" | "executor" | "panel">;

export interface Host {
  /** the group's open instances (of `app`), as they were opened: its records read first */
  instancesOf(group: string, app?: string | null): Promise<Instance[]>;
  /** an open instance by its id, as held now (no read) */
  held(id: string): Instance | undefined;
  /** the group's open instances held now, each with the agents attached to it (no read) */
  heldOf(group: string): [Instance, string[]][];
  /** the agents attached to an instance */
  agentsOf(id: string): string[];
  /** an agent attached (`by`: user, task, group, platform, access, adopted); an AppError for an instance not there */
  attach(group: string, id: string, channel: string, by?: string): Promise<void>;
  detach(group: string, id: string, channel: string, by?: string): Promise<void>;
  /** the app found by its name (null: none) -- (2026-12-15) or as another Lighthouse instance that hosts it keeps it */
  app(name: string): AppSeen | null;
  /** (I5b) the Lighthouse instance that owns instance `id`, where it is another: where it runs; null: this one's */
  elsewhere?(id: string): { name: string; machine?: string } | null;
  /** (2026-12-15) the other Lighthouse instances that host app `name`, where this one does not (apps/apps_there.ts):
   * none, an app this one hosts (or none does) */
  hostedBy?(name: string): { name: string; machine?: string }[];
  /** an agent told of a change of what it may use: a message in its conversation, its record kept beside it */
  tellAgent(group: string, channel: string, text: string, record: Record<string, unknown>): Promise<void>;
  /** the group's instance `id` (its records read first); an AppError 404 for none */
  instance(group: string, id: string): Promise<Instance>;
  /** the instance moved to group `to`, with its task's or folder's actors -> it, moved */
  regroup(group: string, id: string, to: string): Promise<Instance>;
  /** the instance closed (`by`: user, app, group): its backend told, its agents detached */
  closeInstance(group: string, id: string, by?: string): Promise<void>;
  /** the group `was` (its title `title`) merged into `instance`'s: what the app keeps for `was` carried there */
  folded(was: string, instance: Instance, title: string): Promise<void>;
}

/** An app's own agents (apps/' `own_agents`: the agent an app started for one of its instances): read here, written
 * by apps/ (step 15.5) -- `put` and `forget` none until then. */
export interface OwnAgents {
  /** {agent: [app, instance]} */
  every(): Map<string, [string, string]>;
  of(agent: string): [string, string] | null;
  ofInstance(instance: string): string[];
  put?(agent: string, app: string, instance: string): void;
  forget?(agent: string): void;
}

/** What apps/instances.ts tells relationships/ of the instances (relationships/ gives them as it builds them). */
export type InstanceHooks = {
  /** told each group read: task_links.ts's `onLoad` */
  loaded: (group: string) => Promise<void>;
  /** the page told a group's instances' word changed (the home read again) */
  told: (group: string) => void;
  /** whether an agent may be attached (task_links.ts's `attachable`: not a coordinator agent) */
  attachable: (group: string, channel: string) => Promise<boolean>;
};

// The marks the user puts on the list (relationships/marks/): actors saved for later, when each was last looked at,
// groups hidden or kept in view.
/** {group: {channel: when saved}} */
export type SavedMarks = Record<string, Record<string, string>>;

export interface Marks {
  /** every actor saved, {group: {channel: when}}: {} when none is kept */
  saved(): SavedMarks;
  /** the actor saved for later (`save`) or no longer -> every one saved after */
  choose(group: string, channel: string, save: boolean): SavedMarks;
  /** {group: {channel: its last when looked at}}: null when none was ever kept */
  seen(): Record<string, Record<string, number>> | null;
  /** {group: "hidden" | "shown"} */
  hiding(): Record<string, string>;
}

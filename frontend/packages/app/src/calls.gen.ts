// The `lighthouse` object's calls as an app's backend in TypeScript makes them (@lighthouse/app), generated from the
// interface's definition (lighthouse/platform/protocols/definition.json) by
// frontend/packages/app/scripts/gen-app.mjs: `pnpm gen:app` writes it again, and `pnpm check:app` fails when it is
// stale. Not edited by hand.
//
// A call's required parameters are its arguments, in order; its optional ones an object after them, by name; one
// answered by a stream returns a LighthouseStream. Its failure rejects with a LighthouseError of its kind (errors.ts).
import type { LighthouseStream } from "@lighthouse/protocol";

export type JSONObject = Record<string, unknown>;

/** Protocol 1.32: within a major version only additions. */
export const PROTOCOL = "1.32";
/** The media type of a stream of frames (a request answered with Response.stream). */
export const FRAMES = "application/vnd.lighthouse.frames";
/** The calls of the unbound object: the app's own, not one instance's. */
export const UNBOUND: readonly string[] = [
  "instances.list",
  "data.folder",
  "data.home",
  "settings.get",
  "status.set",
  "machines.list",
  "machines.add",
  "machines.remove",
];

/** The calls bound to one instance (`lighthouse.at(instance)`): `agents.*`. */
export interface HereAgents {
  /** the channels of the agents attached to the instance */
  attached(): Promise<unknown[]>;
  /** the agents, as the platform lists them: {channel, name, avatar, folder, status} -- (1.25) agent, the same id as channel -- and (1.2) hue (its avatar's), said (the first line of its latest message from the user), last (when it last did something), harness, role ("coordinator" for a group's coordinator agent); (1.18) own (whether the app made it for the instance: one of its [[agents]], or one agents.start started attached); all: the group's */
  list(options?: { all?: boolean }): Promise<unknown[]>;
  /** the harnesses an agent can be started on here (agents.start's `harness`), the default first: [{name, label}]. 1.2 */
  harnesses(): Promise<unknown[]>;
  /** an agent attached to the instance */
  attach(agent: string): Promise<void>;
  detach(agent: string): Promise<void>;
  /** {status, turn_over, asking, failing, stopped, name}: what it is doing */
  state(agent: string): Promise<JSONObject>;
  /** each agent's state as it changes: items {channel, state} -- (1.25) and agent, the same id as channel */
  states(options?: { all?: boolean }, each?: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  states(each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** a message to it, as the user, as Chat sends one -> {channel} -- (1.25) and agent, the same id; an agent not attached: capability message_actors -- "gatherer" its group's coordinator agent, started if it has none (1.2); `kind` (1.11): one of the app's [[messages]] kinds, `fields` its data -- the message kept as the app's, not the user's (by_user as its manifest says), and drawn by its kind's shape; a kind it doesn't declare refused (capability `message_agents`) */
  send(agent: string, text: string, options?: { kind?: string; fields?: JSONObject }): Promise<JSONObject>;
  /** what it asks answered, as the user (capability `message_agents`) */
  answer(agent: string, call: string, choice: JSONObject): Promise<void>;
  /** its turn stopped (Esc) (capability `message_agents`) */
  interrupt(agent: string): Promise<void>;
  /** what it said and did after a row: {items: [{row_id, type, parts}]} (capability `transcript`) */
  transcript(agent: string, options?: { after?: number }): Promise<JSONObject>;
  /** a new agent of the group, its first message `text` as the user -> its channel; attached unless attach=False (capability message_actors); `kind` (1.16): one of the app's [[messages]] kinds, `fields` its data -- its first message kept as the app's, as agents.send's are (capability `message_agents`) */
  start(
    text: string,
    options?: {
      name?: string;
      harness?: string;
      model?: string;
      folder?: string;
      attach?: boolean;
      kind?: string;
      fields?: JSONObject;
    },
  ): Promise<string>;
  /** one of the instance's own agents (agents.list's `own`: one of its [[agents]], or one agents.start started attached) closed, as the list's × closes one: its process ended, a turn it is in cut off, its conversation kept -- one never messaged forgotten; any other agent refused. 1.19 (capability `message_agents`) */
  close(agent: string): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `apps.*`. */
export interface HereApps {
  /** an instance of app `app` -- one capabilities.uses names, never Lighthouse's own or an executor -- for this instance to use: `kept` (the id of one it was given before, which it keeps), while that is open in this instance's group; else one opened there, at this instance's folder, as an agent's apps_open opens one -> {instance, link}: the instance as instances.list has one, and the link that shows it (ag://<app>?instance=<id>). Never another group's, nor one another Lighthouse instance of the server runs. Refused from an instance no longer open. 1.32 (capability `uses`) */
  use(app: string, options?: { kept?: string }): Promise<JSONObject>;
  /** tool `tool` of app `app` -- one capabilities.uses names -- called on instance `target` (its id: an instance of it open in this instance's group, as apps.use gives one) with `args`, as this app: the app called is told a caller with no agent, `app` this app's name and `app_instance` this instance's id, and checks it as its own rules say -> its result, {content, isError}, as an agent's call gets it. A tool the app called refuses comes back as an error result, as an agent reads it. Refused: an instance of another group, one another Lighthouse instance of the server runs (an app's call is never carried to another instance), or a call from an instance no longer open. 1.32 (capability `uses`) */
  call(app: string, target: string, tool: string, options?: { args?: JSONObject }): Promise<JSONObject>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `badges.*`. */
export interface HereBadges {
  /** one of the manifest's [[badges]] set on an agent -- on an agent attached to the instance, or, the app asking `actors`, any agent of the instance's group: `value` the few characters it shows (16 at most; none, or "": the badge taken off), `tip` what a pointer on it reads. Drawn where the agent's row is; kept until set again or taken off, or the instance closes. 1.4 */
  set(badge: string, agent: string, options?: { value?: string; tip?: string }): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `data.*`. */
export interface HereData {
  /** its own folder: <home>/apps/<name>/data */
  folder(): Promise<string>;
  /** Lighthouse's home the platform runs on: its folder (a home copied elsewhere is another). 1.2 */
  home(): Promise<string>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `docs.*`. */
export interface HereDocs {
  /** a folder's entries, each with its writers, the agents that changed it lately: {gatherer, channel, at, how} -- (1.25) and agent, the same id as channel (capability `docs`) */
  listing(dir: string, root: string, options?: { since?: number }): Promise<JSONObject>;
  /** (capability `docs`) */
  about(path: string, root: string): Promise<JSONObject>;
  /** (capability `docs`) */
  create(path: string, root: string, options?: { folder?: boolean }): Promise<JSONObject>;
  /** (capability `docs`) */
  files(dir: string, root: string): Promise<JSONObject>;
  /** the open file's stream: init, update, aware, left, state, failed (Yjs updates as bytes) (capability `docs`) */
  open(
    path: string,
    root: string,
    client: number,
    options?: { hold?: string },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  open(path: string, root: string, client: number, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** (capability `docs`) */
  edit(path: string, root: string, update: Uint8Array): Promise<JSONObject>;
  /** (capability `docs`) */
  aware(path: string, root: string, update: Uint8Array): Promise<void>;
  /** (capability `docs`) */
  hold(path: string, root: string, how: string): Promise<JSONObject>;
  /** (capability `docs`) */
  state(path: string, root: string): Promise<JSONObject>;
  /** (capability `docs`) */
  view(
    path: string,
    root: string,
    options?: { agent?: string; /** @deprecated the agent, as it was named before: use `agent` */ channel?: string },
  ): Promise<string>;
  /** (capability `docs`) */
  put(path: string, root: string, seen: string, wanted: string, by: JSONObject, how: string): Promise<JSONObject>;
  /** (capability `docs`) */
  save(path: string, root: string): Promise<JSONObject>;
  /** (capability `docs`) */
  settle(
    path: string,
    root: string,
    conflict: string,
    take: string,
    options?: { text?: string; theirs?: string; mine?: string },
  ): Promise<JSONObject>;
  /** (capability `docs`) */
  clearZone(path: string, root: string): Promise<JSONObject>;
  /** (capability `docs`) */
  branches(root: string): Promise<unknown[]>;
  /** (capability `docs`) */
  approve(session: string, on: boolean): Promise<void>;
  /** (capability `docs`) */
  decide(session: string, path: string, take: string): Promise<void>;
  /** (capability `docs`) */
  changes(agent: string, path: string, since: number, options?: { cwd?: string }): Promise<JSONObject>;
  /** who changed what in the folders since then: {path: [{gatherer, channel, at, how}]} -- (1.25) each with agent, the same id as channel (capability `docs`) */
  writers(dirs: unknown[], since: number): Promise<JSONObject>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `edits.*`. */
export interface HereEdits {
  /** whether `caller` -- a tool call's caller as the app was handed it, an agent of the instance's group -- may change the file at `path` now: why not, or null. The edit guard an agent's own edit tools are held to (each app it may use that asks `edit_guard`, asked of a file it has open), asked by an app before it changes a file for an agent (an executor, before a write). 1.6 */
  check(path: string, caller: JSONObject): Promise<string>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `events.*`. */
export interface HereEvents {
  /** its own types, the context types, and those its capability `reads` names; oldest first: each {row_id, type, payload, text, at, properties} -- (1.25) and agent, the agent it is of (its properties' channel), null for none */
  read(
    types: unknown[],
    options?: {
      after?: number;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
      limit?: number;
    },
  ): Promise<unknown[]>;
  /** each as it is stored, as events.read has it (agent: 1.25); channel (1.2): those in that agent's channel alone */
  subscribe(
    types: unknown[],
    options?: {
      after?: number;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
    },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  subscribe(types: unknown[], each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** its own types, or context_stream / environment_update for an agent to see (channel: that agent) -- the context types need capability `context` (1.2) */
  insert(
    events: unknown[],
    options?: { agent?: string; /** @deprecated the agent, as it was named before: use `agent` */ channel?: string },
  ): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `instances.*`. */
export interface HereInstances {
  /** the app's open instances, in every group */
  list(): Promise<unknown[]>;
  /** the instance ended by its own app (a shell that exited): closed as the user closes one -- its agents detached, its `close` handler told, out of its task. 1.3 */
  close(): Promise<void>;
  /** (Files) the machines the Files instance can show, this Lighthouse's own (`local`) first: [{name, label, state, why, current, view?}] -- `state` "reachable" or "unreachable" (`why`: in words), `current` the one it shows now, listed even where it is gone, with `view`, the placement it shows (`<machine>@<moves>`): what instances.move's `view` and the panel's requests (`files_view`) are checked against. Any other app refused. 1.23 (capability `docs`) */
  machines(): Promise<unknown[]>;
  /** (Files) the Files instance shown on machine `machine` from now on (one instances.machines offers, reachable), at `folder` there (none: the home folder there) -> the instance, as instances.list has it. `view`: the placement the panel shows (instances.machines' `view`): refused if it has moved since. Nothing is copied, and nothing falls back to another machine: a folder not found there, the machine not reached, or the instance closed or moved meanwhile refuses it with the instance unchanged. Moves and closes of one instance run in turn. Its agents stay attached. Any other app refused, and an instance another Lighthouse instance opened. 1.23 (capability `docs`) */
  move(machine: string, options?: { folder?: string; view?: string }): Promise<JSONObject>;
  /** what the instance shows now, said by its own app as it changes (a Browser's page): its title -- one line, 120 characters at most; "": none, its app's label shown -- which names it in the Dock's menu and the list, under the user's name for it where they gave one; and `detail`, a line more that says which it is (a Browser's page's address), shown under its title in the Dock's menu in place of its folder -- none, or "": its folder there, as before. Kept while the instance runs, not recorded: the title its `open` handler gave is the one it has again as it opens, until said again. An instance another Lighthouse instance opened is said by that one. 1.29 */
  retitle(title: string, options?: { detail?: string }): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `machines.*`. */
export interface HereMachines {
  /** the machines the home reaches, the home itself (`local`) first: [{name, reach, home, state, since}] -- `reach` the command that gives a pipe to it, `home` its Lighthouse folder there, `state` "reachable" or "unreachable" (`since`: when it was lost, or null). 1.6 (capability `machines`) */
  list(): Promise<unknown[]>;
  /** a machine added to the home's list, or changed: `reach` the command that gives a pipe to it (["ssh", "vm", "python3", "-"]), `home` its Lighthouse folder there (none: ~/.lighthouse-node) -> it, as machines.list says it. A link to it is kept up from then on, its supervisor started there through it. 1.6 (capability `machines`) */
  add(name: string, reach: unknown[], options?: { home?: string }): Promise<JSONObject>;
  /** a machine taken off the home's list: its link closed (what runs there runs on). 1.6 (capability `machines`) */
  remove(name: string): Promise<void>;
  /** a port of a machine (none named: the one the instance runs on) reachable from the home -> {machine, port, address}: `address` ("127.0.0.1:<p>") where the home reaches it -- the port itself on the home's own machine, else a forward of it. 1.6 (capability `machines`) */
  port(port: number, options?: { machine?: string }): Promise<JSONObject>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `notices.*`. */
export interface HereNotices {
  /** -> its id (capability `notify`) */
  send(title: string, options?: { text?: string; key?: string; show?: unknown[]; where?: JSONObject }): Promise<string>;
  /** by id, or every one of a key (capability `notify`) */
  clear(which: string): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `panels.*`. */
export interface HerePanels {
  /** to every open panel of the instance (its ui.on_message) */
  tell(message: JSONObject): Promise<void>;
  /** how many panels of the instance are open */
  count(): Promise<number>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `settings.*`. */
export interface HereSettings {
  /** {name: value} of each of its manifest's [[settings]]: the user's, else its default. 1.2 */
  get(): Promise<JSONObject>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `status.*`. */
export interface HereStatus {
  /** one of the manifest's [[status]] items set in the top bar: `text` what it shows (40 characters at most; none, or "": hidden), `tip` what a pointer on it reads. The app's own, not an instance's; kept until set again, or the app is uninstalled. 1.4 */
  set(item: string, options?: { text?: string; tip?: string }): Promise<void>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`): `tools.*`. */
export interface HereTools {
  call(tool: string, args: JSONObject): Promise<JSONObject>;
}

/** The calls bound to one instance (`lighthouse.at(instance)`), part by part. */
export interface HereCalls {
  readonly agents: HereAgents;
  readonly apps: HereApps;
  readonly badges: HereBadges;
  readonly data: HereData;
  readonly docs: HereDocs;
  readonly edits: HereEdits;
  readonly events: HereEvents;
  readonly instances: HereInstances;
  readonly machines: HereMachines;
  readonly notices: HereNotices;
  readonly panels: HerePanels;
  readonly settings: HereSettings;
  readonly status: HereStatus;
  readonly tools: HereTools;
}

/** The app's own calls, bound to no instance (`lighthouse`): `data.*`. */
export interface LighthouseData {
  /** its own folder: <home>/apps/<name>/data */
  folder(): Promise<string>;
  /** Lighthouse's home the platform runs on: its folder (a home copied elsewhere is another). 1.2 */
  home(): Promise<string>;
}

/** The app's own calls, bound to no instance (`lighthouse`): `instances.*`. */
export interface LighthouseInstances {
  /** the app's open instances, in every group */
  list(): Promise<unknown[]>;
}

/** The app's own calls, bound to no instance (`lighthouse`): `machines.*`. */
export interface LighthouseMachines {
  /** the machines the home reaches, the home itself (`local`) first: [{name, reach, home, state, since}] -- `reach` the command that gives a pipe to it, `home` its Lighthouse folder there, `state` "reachable" or "unreachable" (`since`: when it was lost, or null). 1.6 (capability `machines`) */
  list(): Promise<unknown[]>;
  /** a machine added to the home's list, or changed: `reach` the command that gives a pipe to it (["ssh", "vm", "python3", "-"]), `home` its Lighthouse folder there (none: ~/.lighthouse-node) -> it, as machines.list says it. A link to it is kept up from then on, its supervisor started there through it. 1.6 (capability `machines`) */
  add(name: string, reach: unknown[], options?: { home?: string }): Promise<JSONObject>;
  /** a machine taken off the home's list: its link closed (what runs there runs on). 1.6 (capability `machines`) */
  remove(name: string): Promise<void>;
}

/** The app's own calls, bound to no instance (`lighthouse`): `settings.*`. */
export interface LighthouseSettings {
  /** {name: value} of each of its manifest's [[settings]]: the user's, else its default. 1.2 */
  get(): Promise<JSONObject>;
}

/** The app's own calls, bound to no instance (`lighthouse`): `status.*`. */
export interface LighthouseStatus {
  /** one of the manifest's [[status]] items set in the top bar: `text` what it shows (40 characters at most; none, or "": hidden), `tip` what a pointer on it reads. The app's own, not an instance's; kept until set again, or the app is uninstalled. 1.4 */
  set(item: string, options?: { text?: string; tip?: string }): Promise<void>;
}

/** The app's own calls, bound to no instance (`lighthouse`), part by part. */
export interface LighthouseCalls {
  readonly data: LighthouseData;
  readonly instances: LighthouseInstances;
  readonly machines: LighthouseMachines;
  readonly settings: LighthouseSettings;
  readonly status: LighthouseStatus;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `access.*`. */
export interface SystemAccess {
  /** (1.14) the app instances the agent of `call` may use now, each with why (its task, its group, it coordinates the group) and who else is in that task; the apps every agent of its group may use -> {coordinator, group_apps, instances: [{id, app, name, folder, shown, why, others}]} (capability `coordinate`) */
  usable(call: string): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `actors.*`. */
export interface SystemActors {
  /** (1.14) one of `lighthouse agents`' list operations for the agent of `call` -- folders, folder, move, save, unsave, alone, with its arguments as the command gives them (ref, folder, unfiled, do, name, to, group, refs) -- what it may file, reach and name decided as for that agent -> its answer (capability `coordinate`) */
  listOp(call: string, op: string, options?: { args?: JSONObject }): Promise<JSONObject>;
  /** (1.15) the agent call actors_<op> -- send, new, close, wait, list, show, who, coordinators or apps, no other -- made as the agent whose tool call `call` names, while it is answered, with `args` as the tool takes them -> its result {content, isError} as the tool answers it; a new subagent not started to stay (`new`, subagent, not stay), or a follow-up its starter sends one closed once it answered (`send`), with its CLOSE_ANSWERED grant: `grant`, `subagent` (capability `coordinate`) */
  callAs(call: string, op: string, options?: { args?: JSONObject }): Promise<JSONObject>;
  /** (1.15, step 37.3b) each agent of `refs` (their ids) as `lighthouse agents watches` shows it to the agent whose tool call `call` names, while it is answered -- {id} alone for one it does not reach -> {shown} (capability `coordinate`) */
  shown(call: string, refs: unknown[]): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `agents.*`. */
export interface SystemAgents {
  /** the user's own message to any agent of the home, as Chat sends it -> {channel, queued, terminal}: `cid` the send's id, which agents.view's turns tell the message it became by; a terminal it opens cols x rows, `fullscreen`; `group`, an agent's not started here. Refused while its message box can't take it (busy); `said` ({kind, fields, by_user}): the calling app's own message, kept as from it (its sender the app, set here), `note`: not typed, never waking it, kept as a note its next model call carries, once per `cid` (needs `said`) (capability `chat`) */
  send(
    agent: string,
    text: string,
    options?: {
      kind?: string;
      fields?: JSONObject;
      cid?: string;
      said?: JSONObject;
      note?: boolean;
      cols?: number;
      rows?: number;
      fullscreen?: boolean;
      group?: string;
    },
  ): Promise<JSONObject>;
  /** what any agent of the home asks answered, as the user (capability `chat`) */
  answer(agent: string, call: string, choice: JSONObject): Promise<void>;
  /** any agent's turn stopped as Chat's Esc stops it: Esc typed into the terminal the platform runs for it, only while it works or asks, or a message opens its turn -- refused while it starts or is idle, where Esc would answer its harness's menu, or rewind (capability `chat`) */
  interrupt(agent: string): Promise<void>;
  /** Dismiss a specific model error or question shown in Chat. (capability `chat`) */
  dismissNotice(agent: string, notice: JSONObject, options?: { group?: string }): Promise<void>;
  /** {status, turn_over, asking, failing, stopped, name} of any agent of the home (capability `chat`) */
  state(agent: string): Promise<JSONObject>;
  /** what any agent of the home said and did after a row, or before one: {items: [{row_id, type, parts}]} (capability `chat`) */
  transcript(agent: string, options?: { after?: number; before?: number; group?: string }): Promise<JSONObject>;
  /** the agent as it changes: `detail`, {detail} (agents.detail's) at once and as the agent changes; and, `actor`, {agent} -- the agent as the home lists it (its session, its state, what it asks, what Esc took back; null: none) -- and {harnesses} ({info, default, terminals}: the harnesses' facts, as the home has them, and whether the platform runs agents' terminals) at once and as the home changes -- what Chat shows of its conversation is Chat's backend's, of agents.events and agents.now (capability `chat`) */
  view(
    agent: string,
    options?: { group?: string; detail?: boolean; actor?: boolean },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  view(agent: string, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** the latest visible text of an agent's streaming reply, at once and as it changes: {live_reply}, null when there is none (capability `chat`) */
  liveReply(
    agent: string,
    options?: { group?: string },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  liveReply(agent: string, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** what ag recorded of the agent: its calls and reads, what is pending, its tasks and builds (the Details view's) (capability `chat`) */
  detail(agent: string, options?: { group?: string }): Promise<JSONObject>;
  /** a file pasted into a message (an image), kept in the home for its agent to read -> {path}, which the message names ([Image: <path>], as Chat writes it); its media type `type`, else guessed from `name` (Launcher uploads are scoped by `draft`; Chat uploads by `channel`) (capability `chat`) */
  upload(
    data: Uint8Array,
    options?: {
      type?: string;
      name?: string;
      draft?: string;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
    },
  ): Promise<JSONObject>;
  /** store the managed images from this Launcher draft on its selected Lighthouse before starting the agent, then return {text} with the destination image references (capability `chat`) */
  stageImages(
    draft: string,
    text: string,
    group: string,
    machine: string,
    options?: { alone?: boolean },
  ): Promise<JSONObject>;
  /** the agent's terminal, cols x rows -- `open`: opened, started if it has none (`fullscreen`: the screen its settings choose); else the one open now, resized (0 x 0: left as it is) -- and what it prints, from all that is kept: items {data (bytes), at (where they end), reset (they start over: a full screen drawn again)}, then {exit: its code} once its process ends ({exit: null, none: true}: it had none) (capability `chat`) */
  terminal(
    agent: string,
    cols: number,
    rows: number,
    options?: { open?: boolean; fullscreen?: boolean; group?: string },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  terminal(agent: string, cols: number, rows: number, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** what was typed in the agent's terminal, as typed (UTF-8) (capability `chat`) */
  type(agent: string, data: Uint8Array): Promise<void>;
  /** the agent's terminal's new size (capability `chat`) */
  resize(agent: string, cols: number, rows: number): Promise<void>;
  /** a page of the agent's events (AgentAPI's events: its EventPage) -- after row `after` (its cursor), before row `before`, of `types` alone and none of `skip`, `limit` at most (2000): {events, first, next, more, newest, remade, withdrawn, reads, reads_next, reads_more}; each event {row, type, at, agent, text, payload, properties, parts, cut}, a conversation's as its harness's rules read it (`parts`, an answer's piece as it came too: `reply_part`'s; a call's `label`, a shell command's `writes` (the files it says it changes), a result's `spawned`; its text and payload as stored too with `stored`), every body longer than `preview` characters (4000; 0: none cut) cut to it -- the user's and the model's words and its thinking never -- where, its `cut`; `next` the cursor to read on from; `withdrawn`, the agent's events withdrawn now; `reads`, its model calls after read `reads_after` (-1: from the one before the page's first row); `newest` ({type: n}): of each type it names, its newest n alone; `spans`: each text sent once, the page's `spans` saying where the others were, for its reader to put back (AgentAPI's Span); `uncut`: of these types, no body cut; `tail` (n): the latest turn before `before` as Chat draws it -- its start, its n newest conversation events and what of the rest it draws, whole, the rest outlined (`outline`: {types, names, ids, senders, events}; `tail_from`, `turn_count`); `openings`: each turn's start beside the page (`openings`: [{row, at, text, kind, sender}]) -- with `tail`, the user messages before the turn that open none too (`others`: [[row, at, kind, words]]); `digests`: of its records, each whose message is stored with its words' digest (capability `chat`) */
  events(
    agent: string,
    options?: {
      group?: string;
      after?: number;
      before?: number;
      types?: unknown[];
      skip?: unknown[];
      limit?: number;
      preview?: number;
      stored?: boolean;
      reads_after?: number;
      newest?: JSONObject;
      spans?: boolean;
      uncut?: unknown[];
      tail?: number;
      openings?: boolean;
      digests?: boolean;
    },
  ): Promise<JSONObject>;
  /** the agent's events as they are stored: items {page} -- agents.events' pages from the cursor `after` to the newest, at once (the first even when empty), then a page each time more are stored or its withdrawn events change, read on from the page before's `next` (and `reads_next`, its reads asked); after a page `remade` (its database made again) read again from the start; `uncut`, as agents.events' (capability `chat`) */
  watchEvents(
    agent: string,
    options?: {
      group?: string;
      after?: number;
      types?: unknown[];
      skip?: unknown[];
      limit?: number;
      preview?: number;
      stored?: boolean;
      reads_after?: number;
      uncut?: unknown[];
    },
    each?: (item: JSONObject) => void,
  ): LighthouseStream<JSONObject>;
  watchEvents(agent: string, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** one body of the agent's event of row `row`, whole -- the value at `path` in it, a cut's (agents.events'): {value} (capability `chat`) */
  eventBody(agent: string, row: number, path: unknown[], options?: { group?: string }): Promise<JSONObject>;
  /** a turn's files and commands as Chat's files panel shows them, of what ag's hook recorded: every file its calls touched, without its lines, and every call -- {files, commands, count}; the turn by its message's row `start`, the next turn's `next` (none: the latest), the turn before's `floor`, `late` where its calls' late results are looked for up to, `left_out` the rows the context leaves out (events the harness took back); paths read from `cwd`. `part` the part of them Chat draws or opens: "head" (the latest 2 commands by their lines, each before them by its kind alone), "lines" (commands `first` to `last` by their lines), "one" (command `index` whole), "files" (the files alone); none: all (AgentAPI's turn_files) (capability `chat`) */
  turnFiles(
    agent: string,
    start: number,
    options?: {
      next?: number;
      floor?: number;
      late?: number;
      cwd?: string;
      left_out?: unknown[];
      part?: string;
      first?: number;
      last?: number;
      index?: number;
      group?: string;
    },
  ): Promise<JSONObject>;
  /** one file of a turn's files (agents.turn_files'), its sources each with its lines: {path, sources} -- sources null where the turn touched no such file (AgentAPI's turn_file) (capability `chat`) */
  turnFile(
    agent: string,
    start: number,
    path: string,
    options?: { next?: number; floor?: number; late?: number; cwd?: string; left_out?: unknown[]; group?: string },
  ): Promise<JSONObject>;
  /** what each of a run of turns did, for Chat to show of a turn it holds by its message alone: the turns from each row of `starts` to the next, the last to `end` (none: the newest) -- {counts: [{row, calls, replied}]}, how many commands each one's calls made, and whether the agent said or thought anything in it (AgentAPI's turn_counts) (capability `chat`) */
  turnCounts(
    agent: string,
    starts: unknown[],
    options?: { end?: number; left_out?: unknown[]; group?: string },
  ): Promise<JSONObject>;
  /** what is the agent's now and not an event, as the home lists it -- the record home.watch carries to the Sidebar, as AgentAPI's AgentNow: items {now} at once and each time it changes -- {agent, group, status (the page's word), code (the state's own), turn_over, running, stopped, cut_off, cut, stop, failing, asking, background, taken_back, queued (the runtime's queue for its terminal), sent (the messages sent from Chat, as each came), ended, terminal: {open, shown, box, stopped_at, typed}, harness, esc_takes_back, queue_ends_with_process} -- null: the home lists no such agent (capability `chat`) */
  now(agent: string, options?: { group?: string }, each?: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  now(agent: string, each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** the image a call's result holds, as stored in event `row`: {type, data (bytes)} (capability `chat`) */
  image(row: number, call: string, options?: { group?: string }): Promise<JSONObject>;
  /** what is at each of `paths` (64 at most) on the agent's machine, as its executor sees it (its own, else its task's, else its Local one; none: this machine's), asked for no agent: nothing recorded -> {machine, paths: [{path (as there: a relative one from its executor's folder, `~` expanded), type: "file", "folder", "other", or null -- nothing there, or not one the executor may reach}]} (capability `chat`) */
  paths(agent: string, paths: unknown[], options?: { group?: string }): Promise<JSONObject>;
  /** a picture file on the agent's machine, read as agents.paths looks (its executor's `read`, for no agent; none: this machine's) -> {type (its media type, by its name), data (bytes), path (as there, as agents.paths says it)}. Refused: not a picture a browser draws (invalid), bigger than 8 MB, not there or not reached (not_found) (capability `chat`) */
  imageFile(agent: string, path: string, options?: { group?: string }): Promise<JSONObject>;
  /** the agent's own events from row `first` (to `last`), each clipped -- to its newest, what its model answered that no call has stored yet (the Messages view's) (capability `chat`) */
  history(agent: string, first: number, options?: { last?: number; group?: string }): Promise<JSONObject>;
  /** the context one model call (`read`) was given: each item, in order (Details) (capability `chat`) */
  context(read: number, options?: { group?: string }): Promise<JSONObject>;
  /** the user's name for the agent ("": none), given to its harness too -> {name, store, error, terminal} (capability `chat`) */
  rename(
    agent: string,
    name: string,
    options?: { group?: string; harness?: string; cwd?: string },
  ): Promise<JSONObject>;
  /** the agent closed, as the list's × closes it: its process ended (its turn cut off) (capability `chat`) */
  close(agent: string): Promise<void>;
  /** a closed agent started again with no message: its terminal opened, cols x rows (the Terminal view's Open again) (capability `chat`) */
  reopen(
    agent: string,
    options?: { cols?: number; rows?: number; fullscreen?: boolean; group?: string },
  ): Promise<void>;
  /** an agent that never started -- no process, no conversation -- forgotten (capability `chat`) */
  discard(agent: string): Promise<void>;
  /** the group's events after row `after` (the agent's alone, with `channel`), light, oldest first, `limit` at most (5000): {events: [{row_id, channel, type, tokens, at, text}], more} -- each one's `text` the first `preview` characters (300) of its words, its spaces made one: a user message's as ag cleaned it, a tool call's line; {error}: no database, nothing stored yet (capability `chat`) */
  groupEvents(options?: {
    group?: string;
    agent?: string;
    /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
    after?: number;
    limit?: number;
    preview?: number;
  }): Promise<JSONObject>;
  /** what ag's context made of the group's history (the agent's alone, with `channel`): {tasks: [{channel, index, name, description, first_row, last_row, tokens}], builds: {channel: {since, build_id, status, reason, started, finished, error}}} -- each agent's tasks, and its latest build with the user messages it has since (capability `chat`) */
  tasks(options?: {
    group?: string;
    agent?: string;
    /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
  }): Promise<JSONObject>;
  /** the group's events (the agent's alone, with `channel`) whose words hold `q`, any case, oldest first, `limit` at most (2000): {hits: [{row_id, text, before, after}], more} -- `text` the words around the first match, `around` characters (90) either side, `before` and `after` whether its words go on past it (capability `chat`) */
  find(
    q: string,
    options?: {
      group?: string;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
      around?: number;
      limit?: number;
    },
  ): Promise<JSONObject>;
  /** picked events (each a row, or a [first, last] run), whole, oldest first, each in parts: {rows (as runs), events: [{row_id, channel, type, tokens, at, parts}], agents: {channel: {cwd, user_messages}}} -- of each agent among them its working directory and the rows of all its user messages; refused: none picked, too many, none of the group's (capability `chat`) */
  pickedEvents(rows: unknown[], options?: { group?: string }): Promise<JSONObject>;
  /** picked events (each a row, or a [first, last] run) as stored, oldest first: {events: [{row_id, channel, type, at, tokens, text, payload}]}, each payload parsed (capability `chat`) */
  storedEvents(rows: unknown[], options?: { group?: string }): Promise<JSONObject>;
  /** one event, as the transcript shows it, in parts: {row_id, type, parts} (capability `chat`) */
  eventParts(row: number, options?: { group?: string }): Promise<JSONObject>;
  /** a new agent of `group`, with no message yet -- on `harness` (none: the default), in `cwd`; `alone`: on its own from its start, run under `group`; its own executor (where its harness has a machine part) on `machine` (none or `local`: the home's own, This Mac; else one machines.list names) at `folder` there (a full path, `~/...` from its user's home there; none: `cwd` on This Mac, else `~/<cwd's last part>`), placed on that machine first where it is not yet; (32.3d1) `machine` a client of this home (one that joined it: machines.list's `client`): its run there too, in that folder (made there where it is not), Claude Code and Codex alone; (step 34b) `commands_on`: the instance its own executor opens on when not where it runs (`local`: this home's own, at `cwd`; another: at `~/<cwd's last part>` there, placed first) -- beside a `machine` that is a full client, or alone with its run here; none: where it runs (a plain `machine`: that machine, as before) -> its session ({session_id, gatherer, harness, cwd, status, ...}), which agents.send messages. Refused, nothing started there instead: a client that can't take it (another harness, no window, another commit, unreachable), in its words. Refused before any start: `commands_on` beside a `machine` that is no full client (invalid). (1.28) `commands_folder`: the folder there its commands' executor opens at, with `commands_on` (a full path there, `~/...`; none: `~/<cwd's last part>`), placed there first. Refused, the new agent forgotten: a machine named for a harness with no machine part, or its executor not opened there (the machine unreachable or not listed: gone), a folder that is not a full path (invalid) (capability `organize`) */
  create(
    group: string,
    options?: {
      cwd?: string;
      harness?: string;
      model?: string;
      permission_mode?: string;
      alone?: boolean;
      machine?: string;
      folder?: string;
      commands_on?: string;
      commands_folder?: string;
      initial_folder?: string;
    },
  ): Promise<JSONObject>;
  /** (1.14) for the agent whose tool call `call` names, while it is answered: the apps agents are told of, each as listed (/api/apps), and those whose tools it is given by name -> {apps, offered, coordinator} (capability `coordinate`) */
  told(call: string): Promise<JSONObject>;
  /** the coordinator agent over `over` ("folder:<id>" or "all" for the list root), started if it has none. A legacy group name is accepted when it resolves to one folder -> its session (capability `organize`) */
  coordinator(over: string, options?: { cwd?: string; harness?: string }): Promise<JSONObject>;
  /** Switch an existing agent's harness at its next model-call boundary. (capability `chat`) */
  switchHarness(group: string, agent: string, harness: string): Promise<JSONObject>;
  /** (step 25) agent `channel` of `group` given its own executor on `machine` (`local`: the home's own, This Mac; else one machines.list names) at `folder` (a full path there, `~/...` from its user's home there): the executor placed on that machine first where it is not yet (as apps.place places it), its window opened there for the agent alone, in its task, and the agent's own executor before closed -- the agent goes on, its machine tools run there from its next call -> the new executor's instance ({id, app, gatherer, folder, machine?, agent}). Refused: the machine unreachable or not listed (gone), a folder that is not a full path (invalid), no such agent in `group` (not_found) (capability `chat`) */
  executor(group: string, agent: string, machine: string, folder: string): Promise<JSONObject>;
  /** an agent saved for later, or no longer -> every one saved ({group: {channel: when}}) (capability `organize`) */
  save(group: string, agent: string, saved: boolean): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `apps.*`. */
export interface SystemApps {
  /** the apps found -- each its manifest as listed, its panel's origin, its on_task as the user chose it, where a link to something in it opens (`links_open`, step 29.4), and, an app with [[schedules]], its work while none of its instances is open (`background`: "off", "running", or "stopped" by the user until it is next opened) -- and those whose manifest can't be read (`broken`); `group` named, its open instances, the agents attached to each and its tasks, with when they were read (`now`): {apps, broken, instances, attached, tasks?, now?} (as /api/apps) (capability `home`) */
  list(options?: { group?: string }): Promise<JSONObject>;
  /** open an app panel for the agent whose tool call is being answered, in its group and folder under the app's instance policy -> {id, app, folder, link} (capability `coordinate`) */
  openAs(call: string, app: string): Promise<JSONObject>;
  /** app `app`'s instance in `group` (at `folder`, for an app with one per folder or checkout): the open one, or a new one -- `reuse`, of an app with any number, one open at `folder` in no task; `channel`, that agent attached to it as they come to be in one task (unless adding the app to an agent doesn't put it in a task) -> the instance {id, app, gatherer, folder, title, data, name}; `group` "", the home's own -- no group's, kept as a group's are, no agent attached: an app that comes with Lighthouse alone (Settings, a slot's app), which a home with no group has too; `machine` (step 23), the machine it runs on -- its backend there, the app placed there (apps.place) -- none: the home's; `alone` (step 31, provisional): a new one on its own, in a group of one of its own (`self:app:<its id>`), `group` unread (capability `organize`) */
  open(
    app: string,
    group: string,
    options?: {
      folder?: string;
      args?: JSONObject;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
      reuse?: boolean;
      machine?: string;
      alone?: boolean;
    },
  ): Promise<JSONObject>;
  /** a new instance of an app that opens with an agent of its own ([agent] offered), and a new agent in `cwd` attached to it -> {instance, session}; (step 27.3) `machine`: the machine the instance runs on (none: this one), as apps.open's -- its agent runs here; `alone` (step 31, provisional): both on their own -- the agent on its own run under `group`, the instance in its group of one (capability `organize`) */
  start(
    app: string,
    group: string,
    options?: { cwd?: string; harness?: string; model?: string; machine?: string; alone?: boolean },
  ): Promise<JSONObject>;
  /** any app's instance closed as the user closes one: its agents detached, its backend told, out of its task (`group` "": the home's own) (capability `organize`) */
  close(group: string, id: string): Promise<void>;
  /** the user's name for an instance ("": its own title again) -> the instance (capability `organize`) */
  rename(group: string, id: string, name: string): Promise<JSONObject>;
  /** an app the user keeps running in the background (apps.choose's `background`) stopped until it is next opened -- every instance of its closed, none of its schedules run, its backend's process ended -- or, with `run`, started again -> {background} (capability `organize`) */
  background(app: string, run: boolean): Promise<JSONObject>;
  /** an instance put to sleep as its task closes: what runs for it let go of, the instance kept open, in its task (capability `organize`) */
  sleep(group: string, id: string): Promise<void>;
  /** an open instance's word as it changes, what is now first: items {name, attached} -- the user's name for it, the agents attached -- and {closed: by} last as it is closed ("user", "app", "group": its group merged into another) -- the page's frame host's (capability `layout`) */
  watch(group: string, id: string, each?: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** a handler of the instance's panel on connection `panel` called -- intent {kind, data}, link {form, values, part}, notice_opened {where, id}, drop {item, x, y} -- as the page hands a panel what the user did (the page's frame host's) -> {value}: for `drop`, whether the panel took it (waited for), else none (capability `layout`) */
  handle(
    group: string,
    id: string,
    panel: string,
    handler: string,
    options?: { args?: JSONObject },
  ): Promise<JSONObject>;
  /** a connected app's instance shown (step 28): the app started by its `launch` command if it isn't running (its hello's, as it connected before) and waited for, then its `show` handler called -> {shown, started, window: its hello's {pid, bundle, url} or null, why?: what kept it from being shown} (capability `layout`) */
  show(group: string, id: string, options?: { link?: string }): Promise<JSONObject>;
  /** every app installed -- what it gives agents and costs them, what it may do, where it came from, its windows open, its data, its settings -- those it can install from Lighthouse's index, the folders that couldn't load, and the agents' requests waiting for the user's answer (each `who`: the agent as the home names it): {installed, available, found, broken, requests}, the app folders read again first (`found`: what changed since); (step 28) the apps that connected listed among `installed`, each its `origin` "connected" and whether it is `running` (capability `manage_apps`) */
  catalog(): Promise<JSONObject>;
  /** the apps installed from git that have a newer commit: {name: commit} (asks each source) (capability `manage_apps`) */
  updates(): Promise<JSONObject>;
  /** a folder or git URL copied aside and its app.toml checked -> what it is, its staging `id`, and -- one of that name installed -- `installed` and what an update `changes` (capability `manage_apps`) */
  stage(source: string): Promise<JSONObject>;
  /** the staged app installed -- `update`: in place of the one installed, its data kept -- on in every group at once -> {name} (capability `manage_apps`) */
  install(id: string, options?: { update?: boolean }): Promise<JSONObject>;
  /** an app of Lighthouse's index installed in the background, as a home's first run installs it (its Retry, once that failed) -> {name, state} (capability `manage_apps`) */
  retry(name: string): Promise<JSONObject>;
  /** a staged app removed, not installed (capability `manage_apps`) */
  discard(id: string): Promise<void>;
  /** the app uninstalled: its windows close, its backend stops, agents lose its tools at their next start; its data kept unless `data` -> {name, how}; (step 28) an app that connected (no installed app of its name) forgotten -- its windows close, its manifest and its tools go, its log is deleted, its data kept unless `data`; refused while it is running, since it would connect again -> {name, how: "connected"} (capability `manage_apps`) */
  uninstall(name: string, options?: { data?: boolean }): Promise<JSONObject>;
  /** (step 23) app `app` placed on machine `machine` (one machines.list names): its folder copied to <its Lighthouse folder there>/apps/<app>, Lighthouse's SDK beside it (.lighthouse/sdk), what was there before replaced -- so an instance opened there (apps.open's `machine`) runs its backend there, on that machine's Python 3 -> {app, machine, folder} (capability `manage_apps`) */
  place(app: string, machine: string): Promise<JSONObject>;
  /** the user's choices of an app, each given kept: `agent`, opened with an agent of its own or on its own (an app that can have one); `on_task`, what adding it to an agent or a task does ("join", "folder", "no": one it can take); `settings`, {name: value} of its [[settings]], each checked against its type before any is kept, the app told (settings_changed); `links` (step 29.4), where a link to something in it opens, clicked in the page ("window", a new window of the desktop app's; "tab", a screen tab; "here", above what is shown); `background`, whether an app with [[schedules]] goes on running them while none of its instances is open -> {agent?, on_task?, settings?, links?, background?} (capability `manage_apps`) */
  choose(
    app: string,
    options?: { agent?: boolean; on_task?: string; settings?: JSONObject; links?: string; background?: boolean },
  ): Promise<JSONObject>;
  /** the user's answer to an agent's request to install, update or uninstall an app (the home's app_requests): done as asked, or declined; the agent told -> the request, settled (capability `manage_apps`) */
  decide(id: string, approve: boolean): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `commands.*`. */
export interface SystemCommands {
  /** a command the user picked, run: app `app`'s `command` handler given `target` ({point, ...}: what it was picked on, of the shape that point gives) -> what it answers. Refused unless the app offers that command there: in the palette, by a [[menus]] entry at that point, or on its [[status]] item (capability `contributions`) */
  run(app: string, command: string, target: JSONObject): Promise<unknown>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `config.*`. */
export interface SystemConfig {
  /** ag's settings, its config.toml as Settings shows it: {path, exists, text, version, error ("": it parses), env, llm, policies, pollers, cli} (capability `config`) */
  read(): Promise<JSONObject>;
  /** the Gatherer's model set, as `ag model` sets it (`api_base`, `key_env`: none left as they are, "" removed) -> the settings, and `said`: what it runs on, in words. Invalid: no model named (capability `config`) */
  model(model: string, options?: { api_base?: string; key_env?: string }): Promise<JSONObject>;
  /** what a new group gets -- its policy, its pollers -- the group `ag` names by default (`group`), and the harness a new agent starts on where it names none (`harness`, [start] harness: one of the harnesses Lighthouse has, "" none set; step 25), set in config.toml as it was read (`version`) -> the settings. Refused: no config.toml yet, or it changed since; invalid: a policy, poller, name or harness ag would not take (capability `config`) */
  defaults(
    version: string,
    options?: { policy?: string; pollers?: unknown[]; group?: string; harness?: string },
  ): Promise<JSONObject>;
  /** config.toml replaced by `text`, as the user edited the one read (`version`) -> the settings. Invalid: it does not parse; refused: the file changed since (capability `config`) */
  save(text: string, version: string): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `contributions.*`. */
export interface SystemContributions {
  /** what the apps found add to the shared screen (README.md, "Contributions"), now, then again each time it changes: {commands: [{app, label, name, title, icon, palette}], menus: [{app, command, on, when}], badges: [{app, label, badge, title, icon, group, channel, value, tip}], status: [{app, label, item, title, icon, command, text, tip}]} -- for whoever draws a contribution point to draw what is offered there (capability `contributions`) */
  watch(each?: (item: JSONObject) => void): LighthouseStream<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `grants.*`. */
export interface SystemGrants {
  /** (1.15) a grant to tell the agent of `call` once `ref` -- as that agent reaches it -- is done (agents_when) -> {grant, target, group, status}: the grant's token, the platform's record keeping only its hash; (37.3b) `target` as `lighthouse agents when` shows it to the agent, `group` and `status` its; refused for the agent itself, and for one it does not reach (capability `coordinate`) */
  mint(call: string, ref: string): Promise<JSONObject>;
  /** (1.15) a grant of the agent of `call` withdrawn (agents_unwatch) -> {revoked}; refused for another agent's (capability `coordinate`) */
  revoke(call: string, grant: string): Promise<JSONObject>;
  /** (1.15, step 37.3b) the watches the agent layer kept waiting, each word for word with a grant minted here from its own watcher and target, and the subagents open there not started to stay and not touched, each with a grant to close it once it has answered from its own starter (the one other place that mints) -- once each, again only until `grants.handed` says the app keeps it; a watch handed over before and no longer handed out (told by the agent layer meanwhile) has its grant revoked -> {watches, next, subagents}: `next` the number after the highest any watch had (capability `coordinate`) */
  handover(): Promise<JSONObject>;
  /** (1.15, step 37.3b) the handed-over watches `ids`, and subagents `subagents` (their ids), kept by the app: minted no more; the watches no longer looked at by the agent layer -> {handed, subagents} (capability `coordinate`) */
  handed(ids: unknown[], options?: { subagents?: unknown[] }): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `history.*`. */
export interface SystemHistory {
  /** ag asked to build the agent's history now: what its group's policy says came of it (capability `chat`) */
  build(agent: string, options?: { group?: string }): Promise<JSONObject>;
  /** the group's model run, in the background, over `prompt`, `instruction` its system message, logged as `purpose` and put to the agent `channel` too, where one is named: the job as it is given -- {id, group, purpose, agent, prompt_tokens, running} (capability `chat`) */
  complete(
    prompt: string,
    instruction: string,
    options?: {
      purpose?: string;
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
      group?: string;
    },
  ): Promise<JSONObject>;
  /** a history.complete job as it is once it is over, or `wait` seconds (60 at most) have passed: as it was given, and running, model, output, error, finished (capability `chat`) */
  job(job: string, options?: { wait?: number }): Promise<JSONObject>;
  /** a history.complete job stopped (capability `chat`) */
  stop(job: string): Promise<void>;
  /** what the model made -- `kind` agents (an AGENTS.md), memory or skill; `made` {output, memories, name} -- saved where `harness` reads it: `target` dir (the sessions of `directory`) or user (every one). Without `version` the plan: {files: [{path, action, text}], where, note, home, harness, version}; with the plan's, written -> {saved, where}, refused if a file changed since (capability `chat`) */
  save(
    kind: string,
    made: JSONObject,
    target: string,
    options?: { directory?: string; harness?: string; version?: string },
  ): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `home.*`. */
export interface SystemHome {
  /** the home as the platform's list has it, read now (as /api/home): every group and its agents -- each its state, what it asks, its session -- its apps' open notifications; what the user keeps of them (the list's tree: nodes, items; saved, seen; the start group: start_group); the harnesses (harness_info, harnesses), where a new agent starts (cwd, home_dir, permission_modes), the group each open app is in (app_groups), the agents' requests to install an app (app_requests); `topics`, the home's fields wanted (none: all) -- those alone, and `now` (capability `home`) */
  read(options?: { topics?: unknown[] }): Promise<JSONObject>;
  /** the launcher's groups, filing folders, recent working directories, available harnesses and machines (capability `home`) */
  launchOptions(options?: { recent?: boolean }): Promise<JSONObject>;
  /** the home as it changes (the page's stream's): items {home, v} -- the home whole, home.read's, first and again whenever its changes would not do -- then {v, base, changes}: the changes that make the item before's home (`base`, its `v`) this one, each {kind, id, set?, unset?, put?, delete?}: a record of the home by its kind (home, group, agent, app, notice, folders, folder, tasks, task, saved, seen, harness, app_group, app_request) and the keys on the way to it (sync/patch.py); `topics`, the home's fields followed (none: all) -- their records and changes alone, and `now`. A watcher whose home the changes don't fit closes the stream and opens it again: the home whole (capability `home`) */
  watch(options?: { topics?: unknown[] }, each?: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  watch(each: (item: JSONObject) => void): LighthouseStream<JSONObject>;
  /** items of the home the user looked at -- `seen` [[group, item, last], ...], `item` an agent's channel or "app:<instance id>", `last` when what was seen happened -> every one seen ({group: {item: last}}): what an agent's Finished and an app's Notified are counted from (capability `home`) */
  seen(seen: unknown[]): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `machines.*`. */
export interface SystemMachines {
  /** (step 25) a machine added by kind, as the machines service does it (lighthouse/core/machines/jobs.py) -> its job, followed by machines.jobs: `kind` ssh (`fields` {host, user?, key?, port?}), gcloud ({zone, instance, project}), container ({image?, on?: the machine it runs on, `local` by default}) or command ({command}); Python checked there (3.9 or newer); `folder`, a folder of the home's machine, copied in (to `to`, else <its home folder there>/<its name> -- something there already: the job asks first, machines.answer); `home` Lighthouse's folder there (~/.lighthouse-node); then listed, as machines.list says it (capability `manage_apps`) */
  create(
    name: string,
    kind: string,
    options?: { fields?: JSONObject; folder?: string; to?: string; home?: string; folders?: unknown[] },
  ): Promise<JSONObject>;
  /** (step 25) a machine added by kind removed, and what adding it made: its container (only one started for it, still carrying its label), or Lighthouse's folder there where adding made it -> its job. Refused: one added otherwise (`lighthouse machines remove` takes it off the list) (capability `manage_apps`) */
  delete(name: string): Promise<JSONObject>;
  /** (step 25) each add and remove by kind, running or ended in the last ten minutes, oldest first: {id, what, machine, title, state, error, steps: [{text, state, said}], started, ended, result, asking} -- `asking`, what it waits to be answered (machines.answer) (capability `manage_apps`) */
  jobs(): Promise<unknown[]>;
  /** (step 25) the answer to what job `job` asks: a folder there already where one is to be copied -- `choice` into (copy into it), other (into `folder`, a full path there: asked again if that is there too) or skip (no copy) -> the job (capability `manage_apps`) */
  answer(job: string, choice: string, options?: { folder?: string }): Promise<JSONObject>;
  /** (step 25) what is known of each machine listed, and of each added by kind and listed no more: {name, listed, made (added by kind: machines.delete removes it), kind, python, hostname, home_dir, made_home, added, container: {name, host, image}, copied: {from, to, how, files, bytes}, and (Step 25's "Trouble") its link's as the machines service last told it: said (what its reach wrote during its last failed try, the lines worth showing), hint (its cause in plain words, where one is known), next (when it is tried next; null while a try is on, or it is reachable), tries} (capability `manage_apps`) */
  details(): Promise<unknown[]>;
  /** (step 27) a Lighthouse home started on machine `name`, as the machines service does it (lighthouse/core/machines/servers.py) -> its job, followed by machines.jobs: Node and Python checked there, this home's Lighthouse checkout copied in (to `to`, else <its home folder there>/lighthouse; something there already: the job asks first, machines.answer -- into it is an update), installed and built there, and its home `home` (~/.lighthouse) started with its platform on `port` (4200) (capability `manage_apps`) */
  serve(name: string, options?: { home?: string; port?: number; to?: string }): Promise<JSONObject>;
  /** (step 27) the Lighthouse home started on machine `name` stopped (everything of it) -> its job; its folders stay there (capability `manage_apps`) */
  unserve(name: string): Promise<JSONObject>;
  /** (step 27) each Lighthouse home started on a machine: {machine, state: running | stopped | unreachable, code, home, port, address, started, commit} (capability `manage_apps`) */
  servers(): Promise<unknown[]>;
  /** (step 27) a window onto the Lighthouse home started on machine `name` (running): this home's platform run as a window there, which serves that home's page and apps on ports of its own here and passes everything to it -> {machine, url, folder}: the window's address, and its folder (its desktop token there, for the desktop app); the one open already, if there is one (capability `manage_apps`) */
  connect(name: string): Promise<JSONObject>;
  /** (step 27) the window onto machine `name`'s Lighthouse closed -> {closed: whether one was open} (capability `manage_apps`) */
  disconnect(name: string): Promise<JSONObject>;
  /** (step 27.3) this machine lent to the Lighthouse home started on machine `name`: from now on that home reaches it back over the link to `name`, listing it as `named` (default: what this home calls its machine, else its host name), and anything of that home -- its agents included -- can run programs here as this machine's user; -> its job, done once that home reaches it. Off until asked (capability `manage_apps`) */
  lend(name: string, options?: { named?: string }): Promise<JSONObject>;
  /** (step 27.3) this machine taken back from the Lighthouse home on machine `name`: at once, what that home runs here through the link ended and refused from now on; then, as a job, the machine it lists removed there and what it ran here stopped -> its job (capability `manage_apps`) */
  unlend(name: string): Promise<JSONObject>;
  /** (Step 25's "Trouble") machine `name`'s link tried again now, where it is down and waits out its backoff (its backoff from its first again; one being tried, or up: nothing done) -> its state as the machines service had it when asked: {name, state, since, why, tries, said, hint, next, ...} (capability `manage_apps`) */
  retry(name: string): Promise<JSONObject>;
  /** (step 34) the Lighthouse instances found on each machine, its Lighthouse folders looked through, reading only (the machines service's `instances`): [{machine, folders, host, user, found: [{kind: server | client | node, path, running, ...}], said: [{folder, why}], error}] (capability `manage_apps`) */
  instances(): Promise<unknown[]>;
  /** (step 34) machine `name` used as a client of this home from now on: agents' commands and apps may be placed there -> it, as the machines service lists it (capability `manage_apps`) */
  use(name: string): Promise<JSONObject>;
  /** (step 34) machine `name` no longer used as a client of this home: nothing new is placed there; what runs there runs on -> it (capability `manage_apps`) */
  unuse(name: string): Promise<JSONObject>;
  /** (step 35) the folders in `dir` (none: the machine's home folder) on machine `name` (`local`: this one), folders only, for a start box's Browse… -- listed there by a program run once on it through its supervisor, nothing placed or kept -> {dir, home, folders, more}. A read: it adds, removes and reaches no machine (those are `machines`'s). not_found: not listed; unavailable: its link is down or it does not answer; invalid: `dir` is not a folder there. (1.30) `name` another Lighthouse instance of this server (`lighthouse:<id>`, as agents.create's `machine`): its own folders, listed there for a start in `group` (`alone`: one on its own, run under it) -- the data server's router checking it as a launch in that group (launch_forbidden: a group not shared with both; unavailable: that instance not running, or a data server older than router 1.4) (capability `organize`) */
  listing(name: string, options?: { dir?: string; group?: string; alone?: boolean }): Promise<JSONObject>;
  /** (step 34) machine `name`'s Lighthouse folders (`local`: this one's): as they are (`folders` not given), or said ([]: the defaults, ~/.lighthouse, ~/.lighthouse-clients, ~/.lighthouse-node*, again) -> them (capability `manage_apps`) */
  folders(name: string, options?: { folders?: unknown[] }): Promise<unknown[]>;
  /** (step 34) what starting it would run, running nothing, for the user's confirmation: `what` server (a new one on `machine`, its home `folder`), found (the server found stopped at `path`), client (this machine a client of the server found at `path`, in `folder`) -> {what, machine, folder, port, command} (capability `manage_apps`) */
  starting(
    what: string,
    machine: string,
    options?: { path?: string; folder?: string; port?: number; client?: JSONObject },
  ): Promise<JSONObject>;
  /** (step 34) it started, as machines.starting says it, as a job -- the user's click, once confirmed, alone -> its job (capability `manage_apps`) */
  start(
    what: string,
    machine: string,
    options?: { path?: string; folder?: string; port?: number; client?: JSONObject },
  ): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `notify.*`. */
export interface SystemNotify {
  /** an app instance's open notification (`which`: its id, or its key) dismissed by the user, from the list or a pop-up: settled, gone from the home's (capability `notifications`) */
  settle(group: string, id: string, which: string): Promise<void>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `subagents.*`. */
export interface SystemSubagents {
  /** (1.15) each subagent the app keeps ({id, by, grant}) looked at by the agent layer: whether it has answered its starter's turn and is done -> {looked, refused}: one the user touched refused, its grant revoked (capability `coordinate`) */
  look(subagents: unknown[]): Promise<JSONObject>;
  /** (1.15) the subagent closed, if the agent layer finds it answered and the user has not touched it -- its grant used -> {closed} (capability `coordinate`) */
  close(id: string, by: string, grant: string): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `tools.*`. */
export interface SystemTools {
  /** (1.14) the tool `tool` called as the agent of `call` would call it itself -- routed and checked as its own (the instance it may use; `args`' instance) -> the tool's result {content, isError}; a tool of the calling app's own refused (capability `coordinate`) */
  callAs(call: string, tool: string, options?: { args?: JSONObject }): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `tree.*`. */
export interface SystemTree {
  /** (1.14) one place of the list as the agent of `call` sees it -- a folder by its path from its root, app:<id> (an app and its own agents), / the top; none, where it is: its folders, agents and app instances (`lighthouse ls`) (capability `coordinate`) */
  ls(call: string, options?: { path?: string }): Promise<string>;
  /** a new folder named `name` under node `parent` -- a folder ("folder:<n>"); none or "all": at the list's top -- or, `kind` "group", a new group titled `name`, no place in the list (step 35's untie: a group is no node) -> what the change answered, with the list's tree after it: {nodes, items, now}, made: its node (a group's "group:<name>") (capability `organize`) */
  make(name: string, options?: { parent?: string; kind?: string }): Promise<JSONObject>;
  /** a folder's or task's name; `node` "group:<name>": that group's title ("": its own again) -> what the change answered, with the list's tree after it: {nodes, items, now} (capability `organize`) */
  rename(node: string, name: string): Promise<JSONObject>;
  /** (step 35: refiles only, no one's group changed) `items` of group `group` -- agents by their channels, app windows as "app:<id>" -- put under node `to` (a folder, "all" the top), each keeping its group (a task's every item: the task with them; some of them: out of it); in a task of their group ("task:<n>"), joining it. Or one of `nodes`: a folder, into another folder or the top; a task, its items with it -> what the change answered, with the list's tree after it: {nodes, items, now}. `plan` and `keep` are taken and change nothing: there is never anything to ask (capability `organize`) */
  move(
    to: string,
    options?: { items?: unknown[]; group?: string; nodes?: unknown[]; plan?: boolean; keep?: boolean },
  ): Promise<JSONObject>;
  /** a task made of `items` (two or more) of group `group`, where the first of them is, called `name` (none: named by what is in it), each agent attached to its apps -> what the change answered, with the list's tree after it: {nodes, items, now}, task, attached. Refused: the coordinator agent, an app every agent of the group uses (capability `organize`) */
  task(group: string, items: unknown[], options?: { name?: string }): Promise<JSONObject>;
  /** the folder `node` gone, what was in it moved up -> what the change answered, with the list's tree after it: {nodes, items, now} (capability `organize`) */
  remove(node: string): Promise<JSONObject>;
  /** a folder closed: every agent in it closed, whatever its group, its bookmark off, its terminals ended, then it marked closed, with the folders in it -> what the change answered, with the list's tree after it: {nodes, items, now}, left (the agents left open) (capability `organize`) */
  close(node: string): Promise<JSONObject>;
  /** a closed folder open again -> what the change answered, with the list's tree after it: {nodes, items, now} (capability `organize`) */
  reopen(node: string): Promise<JSONObject>;
  /** node `node` (a folder, a task, or "all") kept "hidden" or "shown" in the list ("": as it is) -> what the change answered, with the list's tree after it: {nodes, items, now} (capability `organize`) */
  hide(node: string, choice: string): Promise<JSONObject>;
  /** (step 35) folder `node`'s group setting: the group what starts in it from now on gets -- a group's name, "self:" (on its own), or none (unset: its parent's; at the top, [start] group) -- kept -> {set: {node, group}}, with the list's tree after it: {nodes, items, now}. `move`: everything under it now, whatever its group, put in the group it gives now (the user's "put everything in this folder in one group"), each kept where it is filed (`moved`: those items); with `plan`, what that would move, nothing set: {plans} (capability `organize`) */
  setGroup(node: string, options?: { group?: string; move?: boolean; plan?: boolean }): Promise<JSONObject>;
  /** (step 35) agents (channels) and app windows ("app:<id>") put in group `to` -- the agent layer's move from the group each is in, each kept where it is filed -- or, `to` "self:", each agent on its own where it is -> {regrouped: {to, agents, apps}}, with the list's tree after it: {nodes, items, now}. `plan`: what it would do, to ask first: {plans: [{from, agents, ...}]}. Or `from_group` in place of `items` (capability `organize` too, besides `regroup`): every agent and app window of that group put in `to` -- the merge: it gone (its agents' history kept), nothing in the list moved; its coordinator agent over the group `to`'s where `to` has none, else closed -> {merged: {group, agents, apps, joined, from, crew?}} and the tree; `plan`: {merge: {from, to, agents, before, apps, crew?}} (capability `regroup`) */
  regroup(to: string, options?: { items?: unknown[]; plan?: boolean; from_group?: string }): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `update.*`. */
export interface SystemUpdate {
  /** what updating Lighthouse would do (`lighthouse update --plan`, its repository fetched first): {can, why_not, up_to_date, live, target ({commit, short, subject, date}), changes [{commit, short, subject}], more, files, restarts [{name, label, closes, why}] (the platform's last), full {why, closes} or null (the supervisor's code: every agent ends), backends [{name, label, closes, why, process, pid}] (a running shipped app's backend whose code changes, or that runs the code of before an earlier update: restarted; none in a full restart), stops [{name, label, closes, process, pid}] (a running backend whose app is no longer shipped or installed: stopped), clients [{server, as, folder, restarts, full, why, closes}] (step 32.2c: each client on this machine whose own processes run older code: restarted after the hook servers, its server listing this machine throughout), homeless (no home on this machine: its clients alone restart), install {python, packages}, check (`tests`: the go-live check's {tests, of, suites, minutes, everything}, null where it can't tell), running (an update under way: its progress)} -- and, of the home, `agents` [{agent, name, group, status}] (each open agent: those a full restart ends; those running, whose reply a hook server's restart may cut) and `apps` [{name, label, commit, open}] (each app from git with a newer commit, and how many of its windows are open) -- and (step 32.3a) `old_rule` [{agent, name, group, state, why, since}] (the runs still on the old rule, answered as they say with no run token: waiting, started again with one once their turn is over; kept, started outside the agent service, until they end; starting, started again with one and not ready yet; asking, started again and at a menu or a dialog in its terminal, waiting on the user; and failed, not started again: AgentAPI's `old_rule`) (capability `manage_apps`) */
  plan(options?: { tests?: boolean }): Promise<JSONObject>;
  /** Lighthouse updated to commit `to` (as update.plan named it), on its own (`lighthouse update --start`, which outlives the restarts it makes): the go-live check first unless `force`, then the update, then the `apps` named updated -> {started, log} or {started: false, why} (capability `manage_apps`) */
  start(to: string, options?: { force?: boolean; apps?: unknown[] }): Promise<JSONObject>;
  /** the last update's progress (<home>/run/update.json), null where none ran: {state (running, done, failed), said, started, ended, log, from, to, full, force, apps, steps [{name, label, state (waiting, running, done, failed, skipped), said, at}], step} (capability `manage_apps`) */
  progress(): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone: `watches.*`. */
export interface SystemWatches {
  /** (1.15) each watch the app keeps ({id, group, watcher, target, note, created, seen_running, outcome, grant}) looked at by the agent layer: its group and whether its target was seen at work as they are now, and whether it is due (`tell`, or `moved`, `told_in`) -> {looked, refused}: one whose grant is refused not looked at, said why; one the app ended itself (`ended`: true) not looked at either, its grant closed, said in `refused` (capability `coordinate`) */
  look(watches: unknown[]): Promise<JSONObject>;
  /** (1.15) the watch told, if the agent layer's look finds it due now -- its grant claimed, used once told (or once it cannot be told at all, as the agent layer's own watches), given back where its watcher's box cannot take it now (`busy`: told at a later look) -> {told, due, busy?, failed?, look, retry?, unsettled?}: `retry` (why) where nothing was asked of the telling -- its grant not claimed or the watch not looked at, the database not answering: asked again at a later look; `unsettled` where it was answered and its grant could not be closed: the app ends the watch and says so at a look (`ended`) (capability `coordinate`) */
  tell(watch: JSONObject): Promise<JSONObject>;
}

/** The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone, part by part. */
export interface SystemCalls {
  readonly access: SystemAccess;
  readonly actors: SystemActors;
  readonly agents: SystemAgents;
  readonly apps: SystemApps;
  readonly commands: SystemCommands;
  readonly config: SystemConfig;
  readonly contributions: SystemContributions;
  readonly grants: SystemGrants;
  readonly history: SystemHistory;
  readonly home: SystemHome;
  readonly machines: SystemMachines;
  readonly notify: SystemNotify;
  readonly subagents: SystemSubagents;
  readonly tools: SystemTools;
  readonly tree: SystemTree;
  readonly update: SystemUpdate;
  readonly watches: SystemWatches;
}

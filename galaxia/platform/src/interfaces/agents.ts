// What agents/ asks of the other parts (DESIGN.md, step 15, section 2: agents/ answers what apps ask of agents -- an
// agent's pane (the `chat` capability: views, sends, Esc, answers, terminals, uploads, history), starts (an actor, a
// coordinator), settings (`config`), models), handed in by main.ts. It writes no table: an agent is the agent layer's
// (AgentAPI), the home it lists agents from overview/'s, where instances are and who is attached relationships/', an
// app's own messages and agents apps/'. What it keeps is the files pasted into a message (`<home>/uploads`).
import type { Manifest } from "@galaxia/protocol";
import type { Tool } from "@modelcontextprotocol/sdk/types.js";
import type { Caller, Instance, ToolResult } from "./apps.ts";
import type { Bound } from "./dispatch.ts";
import type { HomeView } from "./overview.ts";
import type { AgentCalls, Jobs } from "./services.ts";
import type { SavedMarks } from "./relationships.ts";

/** A session as the agent layer's table has it (AgentAPI's transitional `sessions`): its row. */
export type Row = Record<string, unknown>;

/** What apps/ does for agents/ (the Python server's AppHost's `send_agent`, `start_agent`, and app_agents.py's
 * Messenger), each refusal an AppError of its status: apps/' Host is one. */
export interface AppsForAgents {
  /** a message of app `app`'s to agent `channel` attached to `instance`, as the user (`message_agents`) */
  sendAgent(app: string, instance: Instance, channel: unknown, text: unknown, said?: object): Promise<void>;
  /** a new agent of app `app`'s own, attached to `instance`, started with `text` (`o`: name, harness, model, folder)
   * -> its channel */
  startAgent(app: string, instance: Instance, text: unknown, o: Row): Promise<string>;
  /** (1.18) the agents an instance's app made for it -- its [[agents]], or one agents.start started attached
   * (own_agents.ts's table): agents.list's `own` (none here: no agent its own) */
  ownAgents?: { ofInstance(instance: string): string[] };
  messenger: {
    /** the message to any agent of group `group`, in its harness's own screen, from `sender` (an app): one not
     * started here taken in first */
    send(group: string, channel: string, text: string, sender: string | null, said?: object | null): Promise<void>;
    /** (1.19) agents.close of an app (`label`): one of `instance`'s own agents closed, any other refused (403) --
     * the gate has checked its `message_agents` and that the instance is its (none here: no app's agents kept) */
    closeOf?(instance: Instance, channel: unknown, label: string): Promise<void>;
  };
}

export interface AgentsParts {
  /** the agent service */
  agents: AgentCalls;
  /** Passive notifications owned by the platform, shown in the agent's pane. */
  notifications?(channels: readonly string[], names: (target: string) => string): Row[];
  /** The actor's stored avatar and presentation, read without assembling Home. */
  avatar?(group: string, channel: string): AvatarFields | null;
  /** overview/: the home as the page gets it (an agent as the home lists it), and the hub a pane's stream waits on */
  home: Pick<HomeView, "read" | "watch" | "drop" | "timing"> & { cached?(): Row | null };
  /** relationships/: the coordinator agent over `node`, started if it has none -> its session (folders/coordinators.py)
   * */
  coordinator(node: string, cwd: string | null, harness: string | null): Promise<Row>;
  /** relationships/: the channels of the agents attached to an instance */
  attached(instance: Bound): string[];
  /** relationships/: the instance a call is bound to, whole (its name, title and data) */
  instance(bound: Bound): Instance;
  /** apps/: an app's messages to agents, and agents of its own started */
  apps: AppsForAgents;
  /** where a file pasted into a message is kept (<home>/uploads) */
  uploads: string;
  /** the one "now", seconds */
  now(): number;
  /** a line on stderr */
  say(line: string): void;
  /** every actor saved for later (relationships/' marks): put_away.ts leaves the others alone */
  saved(): SavedMarks;
  /** Launcher only: persist its choice of folder for an actor started on this copy. */
  initialFiling?(session: Row, folder: string): "queued" | "failed" | "legacy";
  filingStatus?(session: Row): "pending" | "declined" | undefined;
  /** relationships/: a new agent's own executor (step 25), for one whose harness has a machine part -- opened on
   * `where.machine` (none: this one) at `where.folder` (none: the agent's folder), in its task (serving.ts's
   * `openOwn`); agents/starts.ts's `openExecutor` asks it */
  ownExecutor?(session: Row, where?: { machine?: string | null; folder?: string | null }): Promise<unknown>;
  /** relationships/: (step 25.3) the agent of `session` given its own executor on `where.machine` (null: this one) at
   * `where.folder`, its own before closed (relationships.ts's `moveOwn`) -> the new one's instance, as listed.
   * AppError: none opened (409: the executor not placed on that machine) */
  moveExecutor?(session: Row, where: { machine: string | null; folder: string }): Promise<Row>;
  /** installer/: app `app` placed on machine `machine` (apps.place's, the caller asked no `manage_apps`) */
  place?(app: string, machine: string): Promise<unknown>;
  /** machines/: (32.3d1) whether machine `name` is a client of this home -- one that joined it (machines.list's
   * `client`, 1.6), a Lighthouse of its own an agent's run can be placed on -- not a machine lent to it (27.3), nor a
   * plain one (ssh, container) */
  isClient?(name: string): boolean;
  launchAgentThere?(body: Row): Promise<Row | null>;
  stageImagesThere?(body: Row): Promise<Row | null>;
  /** (33.6) whether the agent `channel` was launched with its harness's own machine tools (`[agents] machine_tools =
   * "native"`), as its MCP server's last request said (connections/mcp/agent_routes.ts) and when (`at`, seconds: a
   * word from before its process started is a run before's); undefined: none known -- no request of it yet, or none
   * since this platform started */
  keepsOwnTools?(channel: string): { native: boolean; at: number } | undefined;
  /** The selected executor is hosted on another machine or by another Lighthouse instance. */
  executorElsewhere?(id: string): boolean;
  /** The Lighthouse instance running an agent with no executor window. */
  agentPeer?(session: Row): Promise<string | null>;
  /** relationships/: the window that runs the machine tools of the agent of `session` now, by the executor rule
   * (serving.ts's heldExecutor: its own, else its task's, else its Local one open at its folder); null: none open --
   * agent_files.ts reads the agent's files there */
  executorFor?(session: Row): Promise<Instance | null>;
  /** apps/: tool `tool` of `instance` called by the platform itself, for no agent -- no access asked, nothing recorded
   * (file previews and attachments) */
  callTool?(instance: Instance, tool: string, args: Row): Promise<ToolResult>;
  /** (step 26) the reader touched the agent `channel` (of `group`, where known): messaged it from Chat, answered it,
   * renamed it (relationships/' marks/touched.ts) */
  touched?(channel: string, group?: string | null): void;
}

export interface AvatarFields {
  avatar: string | null;
  avatar_hue: string | null;
  avatar_motion: string | null;
  avatar_hello: string | null;
}

/** Each actor's avatar (agents/avatars.ts), as the overview gives every actor of the home one. */
export interface AvatarsOffered {
  /** each actor of a home (the agent layer's, AgentAPI's `home_agents` shape: {gatherers: [{name, agents}]}) with no
   * picture given one, kept, and every actor's `avatar`, `avatar_hue`, `avatar_motion`, `avatar_hello` set (in place)
   * -> the home */
  avatars<H extends { gatherers: { name: string; agents: Record<string, unknown>[] }[] }>(home: H): H;
  /** The same, every actor's picture as kept and none given: nothing written (a page written with its data inside it,
   * `galaxia --out`) -> the home, and each picture its actors have, {"<kind>/<name>": its SVG's text} */
  avatarsKept<H extends { gatherers: { name: string; agents: Record<string, unknown>[] }[] }>(
    home: H,
  ): [H, Record<string, string>];
}

// ---- the apps' tools for an agent (agents/tools.ts), and its way to them (connections/mcp/)

/** a session's role as its group's coordinator agent (AgentAPI's COORDINATOR) */
export const COORDINATOR = "coordinator";
/** (step 26) what relationships/ marks a session row with where its agent is a lead -- an actor made the coordinator
 * agent of its subagents' folder while it ran (relationships/leads.ts) -- which counts as the ordinary actor it was
 * wherever app access is decided (`coordinatesGroup`) */
export const LEAD = "lead";
/** the apps' MCP server's name: harnesses show its tools as mcp__ag-apps__<app>_<tool> */
export const APPS_SERVER = "ag-apps";

/** The id an actor is known by: the one it was started under (a codex session's, before its thread had one). */
export function actorOf(s: Row): string {
  return String(s.started_as || s.session_id);
}

/** The channels a session's agent is known by in its gatherer's tasks: its session's, and the one it was started
 * under (a codex session's, before its thread had one). */
export function channelsOf(s: Row): string[] {
  return [s.session_id, s.started_as].filter((c) => c).map(String);
}

/** Whether the session `s` is its gatherer's own agent -- a coordinator agent the user started (AgentAPI's COORDINATOR
 * role), not a lead (`LEAD`: a row relationships/ marked, its `marked`) -- given every app on, and may use every
 * instance of its group. A lead, and a row not marked yet, the ordinary actor it was. */
export function coordinatesGroup(s: Row): boolean {
  return s.role === COORDINATOR && s[LEAD] !== true;
}

/** A tool as MCP lists it: its name, description and input schema. */
export type ListedTool = Pick<Tool, "name" | "description" | "inputSchema">;

/** A parameter of an AgentAPI call, as agent_api.json has it: its name, its type (a type expression: a primitive's
 * name, a named type's, or one of {optional, list, tuple, map, either}), its default where it has one (none: required). */
export interface AgentCallParam {
  name: string;
  type: unknown;
  default?: unknown;
  keyword?: boolean;
}

/** An AgentAPI call an agent may make itself (agent_api.json's op whose `callers` name "agent"): its name, what a model
 * is told of it (its `for_agents`, else its `doc`), its parameters in order. */
export interface AgentCall {
  name: string;
  about: string;
  params: AgentCallParam[];
}

/** The AgentAPI calls an agent may make, and the definition's named types their parameters may name (agent_api.json's
 * `types`, each as it has it: an alias, an enum, a record's fields, a union). */
export interface AgentCallsDefined {
  calls: AgentCall[];
  types: Record<string, Record<string, unknown>>;
}

/** What a session's agent is given for the apps at launch (AgentAPI's `Contributions`, as JSON has it -- its own word;
 * not the apps' contributions to the screen, apps/contributions.ts): its tools' servers, hooks, instructions. */
export interface LaunchKit {
  tools: { name: string; url: string; instead: string }[];
  hooks: { when: string; url: string; command: string }[];
  instructions: string;
  pollers: unknown[];
  skills?: Record<string, string>;
  skill_instructions?: string;
  /** (AgentAPI 10.1) where its machine tools go: this server, and its executor's tools' prefix; none, its harness's */
  executor?: { server: string; prefix: string; same_machine?: boolean };
}

/** What agents/' tools (agents/tools.ts) ask of the other parts, handed in by main.ts: the apps agents are given and
 * the executors (apps/), who may use which instance and the instances themselves (relationships/' access, instances,
 * tasks, the list as an agent walks it, serving.ts's rules), and an app's tool called (apps/'). */
/** What relationships/ hands the agents' tools (relationships.ts's `toolParts`): access, serving, tasks, platform_ls. */
export type ServedToolParts = Pick<
  AgentToolsParts,
  | "usable"
  | "shown"
  | "tasks"
  | "treeText"
  | "offered"
  | "resolve"
  | "executorApp"
  | "executorWindow"
  | "machine"
  | "marked"
>;

export interface AgentToolsParts {
  timerChanged?(channel: string): void;
  /** the apps an agent may be told of (apps/' `forAgents`): every app found but the page's own, Lighthouse's that give
   * agents nothing, and the executors -- by name */
  forAgents(): Manifest[];
  /** the apps found with the [executor] role, by name (apps/' `executors`) */
  executors(): Manifest[];
  /** whether `name` is an executor's tool (`<app>_<tool>`): its translations', listed to no agent (apps/') */
  isExecutorTool(name: string): boolean;
  /** the instances the session `row` may use now (of `app`), as they were opened, each with why (access.py's
   * `usable`) */
  usable(row: Row, app?: string | null): Promise<[Instance, string][]>;
  /** the sessions as the agent layer has them now (AgentAPI's `sessions`): each call a galaxia_exec program makes is
   * decided by its agent's row read again from them -- its role, group and folder may change while it runs (a lead
   * made ordinary again: step 26). None: the rows its program started with (a test's) */
  sessions?(): Promise<Row[]>;
  /** an instance as an agent reads it: its app's label, its name, its id (access.py's `shown`) */
  shown(instance: Instance): string;
  /** the apps whose tools an agent is given by name, of those `on` (relationships/' serving.ts) */
  offered(on: Manifest[], gatherer: string, channels: readonly string[], head: boolean): Promise<Manifest[]>;
  /** [app, tool, instance, its own arguments]: the window that serves a call by the actor of `row` (relationships/'
   * serving.ts: its access asked now, a "group" app's window opened on first use; a refusal an AppError) */
  resolve(
    on: Manifest[],
    row: Row,
    name: string,
    given: Record<string, unknown>,
  ): Promise<[string, string, Instance, Record<string, unknown>]>;
  /** a tool of app `app` called on `instance` by `caller` (app_host.py's `call`: asked again whether it may);
   * `reachesAll`, a group's own agent, attached to none; (2026-12-10) `signal`, its agent's call cancelled (its harness's
   * Esc, a call it stopped waiting for stopped): the app's backend told, its handler's `caller.cancelled` set */
  call(
    app: string,
    instance: Instance,
    tool: string,
    args: Record<string, unknown>,
    caller: Caller,
    reachesAll: boolean,
    signal?: AbortSignal,
  ): Promise<ToolResult>;
  /** the app of the executor that runs the machine tools of the agent of `row` -- its task's executor window's, else
   * the Local executor's where every agent is given one; null: none (relationships/' serving.ts) */
  executorApp(executors: readonly Manifest[], row: Row): Promise<string | null>;
  /** that executor's window itself (serving.ts's `executorWindow`), where the parts say it: what says which machine it
   * is on (AgentAPI 11.10: its launch kit's `same_machine`) */
  executorWindow?(executors: readonly Manifest[], row: Row): Promise<Instance | null>;
  /** whether the instance `id` is another Lighthouse instance's (apps/galaxias.ts's `elsewhere`) */
  elsewhere?(id: string): boolean;
  /** a galaxia_exec program's record `kind` (agents/exec.ts's EXEC_TYPES) written in group `group`, in the channel
   * `channel` -- behind, in order with the host's other writes (apps/' `write`); none: not recorded */
  record?(group: string, channel: string, kind: string, payload: Record<string, unknown>): void;
  /** every write queued so far written (apps/' `flush`) */
  flushRecords?(): Promise<void>;
  /** (2026-12-09) an answered program's end told its agent: the galaxia app's note in its channel, the message that
   * starts its next turn where its turn is over (exec.ts's `programRecords`) -- `wake` false (galaxia.notify's): a
   * note its next model call carries, never a turn of its own; none: told no one */
  note?(group: string, channel: string, text: string, said: Record<string, unknown>, wake?: boolean): Promise<void>;
  /** (2026-12-09) where this platform keeps the programs that answered and run on (a file), and its name -- the
   * restart sweep ends a previous run's alone, never another platform's (answered.ts's `sweep`); none: none kept */
  programsAt?: { registry: string; platform: string };
  /** [app, tool, instance, its own arguments]: the window that runs a machine tool's call (an executor's tool, as its
   * translation calls it) by the agent of `row` (serving.ts's executor rule; a refusal an AppError) */
  machine(
    executors: readonly Manifest[],
    row: Row,
    name: string,
    given: Record<string, unknown>,
    assignedOnly?: boolean,
  ): Promise<[string, string, Instance, Record<string, unknown>]>;
  /** the group's tasks: {tasks: [{id, name}], tasked: {item: task id}} (tasks.py's `of`) */
  tasks(gatherer: string): { tasks: { id: number; name: string }[]; tasked: Record<string, number> };
  /** platform_ls for `actor` (its id): what is in one place of the list, as text an agent reads -- a refusal an Error
   * of the list's words (a ValueError's, or the agent layer's) */
  treeText(actor: string, where: string): Promise<string>;
  /** the AgentAPI calls an agent may make, as agent_api.json defines them (connections/services/' AGENT_CALLS): each
   * a tool of its own (agents/actor_tools.ts) */
  agentCalls(): AgentCallsDefined;
  /** one of them asked of the agent service (connections/services/' AgentAPI client): its answer; a refusal thrown
   * (an RpcError of the agent layer's kind and words); `signal` aborted (the agent's harness cancelled its tool call),
   * the call cancelled there */
  ask(op: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown>;
  /** (step 26) a session row with what relationships/ keeps of its agent that app access turns on: `LEAD` for a lead
   * (relationships/' `marked`) -- every row the tools decide by goes through it first */
  marked(row: Row): Row;
  /** (step 33) the jobs a galaxia_exec program runs as (connections/services/jobs.ts); none: no program runs */
  jobs?: Jobs;
}

/** What agents/' tools offer connections/mcp/, which carries an agent's calls to them (its MCP server, `lighthouse apps`'s
 * routes, the agent service's calls back): agents/tools.ts's AgentTools is one. */
export interface AgentToolsOffered {
  /** where the platform serves (http://127.0.0.1:<port>), set once it listens: "" until then */
  origin: string;
  /** (33.6) whether each agent was launched with its harness's own machine tools, by channel (its last MCP request's
   * word, and when: seconds); none of one not heard from since this platform started */
  readonly native: Map<string, { native: boolean; at: number }>;
  /** (RENAME.md, stage C1) The sessions whose MCP server's last request named its tools as before the rename to
   * Lighthouse (no `tool_names=lighthouse`: connections/mcp/agent_routes.ts): what `lighthouse apps` tells one of them is
   * worded as before too; any other's, by the names now (shared/names_now.ts). */
  readonly namedBefore: Set<string>;
  /** the session an actor's id names, of `rows`, else AppError 404 */
  rowOf(rows: readonly Row[], actor: string): Row;
  /** the tools an agent of `gatherer` (any of `channels`; `head`, its coordinator) is given, as MCP lists them */
  tools(
    gatherer: string,
    channels?: readonly string[],
    head?: boolean,
    skillNames?: readonly string[],
    direct?: boolean,
    native?: boolean,
  ): Promise<ListedTool[]>;
  /** The machine tools of this actor's executor. */
  machineTools(row: Row, direct?: boolean): Promise<ListedTool[]>;
  /** what every agent is told of the apps (`cli`: with how to reach them through `lighthouse apps`) */
  instructions(cli?: boolean, head?: boolean, skillNames?: readonly string[], direct?: boolean): string;
  /** a tool called by an actor: MCP's result, a refusal one too; `signal` aborted, its harness no longer waits for it
   * (an agent call cancelled at the agent service) */
  call(
    rows: readonly Row[],
    actor: string,
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<ToolResult>;
  /** (37.3a) `call`, as an agent's own call comes in (its MCP server, `galaxia`): refused, never begun, once the platform
   * stops (`drain`) */
  callOf(
    rows: readonly Row[],
    actor: string,
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
    token?: string | null,
    mcpMetadata?: Record<string, unknown>,
    directMachine?: boolean,
    native?: boolean,
  ): Promise<ToolResult>;
  /** (37.3a) the platform stopping: no new call taken, a long one in flight cut short and answered, the rest given
   * `ms` to finish */
  drain(ms?: number): Promise<void>;
  /** (37.3c) what a call of `name` refused before it began -- the platform stopping, its agent service restarting --
   * is told: not done, to call it again in a few seconds (told.ts's `restarting`) */
  restarting(name: string): string;
  /** what an agent is told of a call of a tool it isn't given now */
  gone(name: string): string;
  /** whether `name` is an executor's tool: called by an agent's translations, listed to none */
  isMachine(name: string): boolean;
  /** whether `name` is a tool of an app on: called even where it is no longer listed (its app's last instance closed) */
  isAppTool(name: string): boolean;
  /** what `lighthouse apps` shows an actor */
  listed(rows: readonly Row[], actor: string): Promise<Record<string, unknown>>;
  /** what the session `s` is given for the apps at launch */
  launchKit(s: Row): Promise<LaunchKit>;
}

/** Who a call made for an agent is (DESIGN.md, "Step 32", 32.2b): shared/run_tokens.ts's RunTokens, which asks the
 * agent service whose run the token a request carries is. connections/mcp/' routes and files/' edit guard ask it. */
export interface RunCheck {
  /** resolves where a call carried by `req` may be made as `actor` (its run's token, or none where its run was given
   * none); throws an HttpError (403: another agent's run, or none where its run has one) else */
  check(
    actor: string,
    req: { headers: Record<string, string>; query: Record<string, string> },
    ended?: number | null,
  ): Promise<void>;
  /** what is kept of `actor`'s calls forgotten: its run closed, its token retired (asked again at its next) */
  forget(actor: string): void;
}

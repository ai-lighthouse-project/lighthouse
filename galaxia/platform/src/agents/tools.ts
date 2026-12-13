// The apps' tools for every agent (moved from the tool gateway, tool_gateway/tools.ts: DESIGN.md "Step 15b", step 4;
// before it application_layer/server/tool_gateway.py): what an agent is given and told of the apps, and its calls of
// them. connections/mcp/ carries them -- each agent's MCP server, /mcp/<actor>, given to every session at launch whose
// harness takes one (the agent layer's to say: Claude Code, codex), the same calls through `galaxia apps` in the
// agent's shell, for any harness (galaxia/cli/apps.py), and agapps from its Python (galaxia/cli/pylib/agapps.py); the
// words an agent reads are told.ts's; which apps an agent may be told of, and the executors, apps/' (for_agents.ts).
//
// Who may use an app's instance is relationships/' access, asked at every call: the agents in the instance's task, or
// every agent of its group (an app whose manifest says `access = "group"`), or the group's coordinator agent. What an
// agent is given by name when it starts is only what it may use then.
//
//     on()                         the apps an agent may be told of: every app installed (found), in every group alike
//                                  (apps/' forAgents)
//     offered(gatherer, channels)  those whose tools an agent is given by name when it starts: each "group" app and
//                                  each app for every agent ("all", 1.13), and each "task" app it may use an instance
//                                  of then (every one, for a coordinator agent)
//     tools(gatherer, channels)    the tools for the apps themselves (told.ts's AG_TOOLS: apps_list, apps_help,
//                                  apps_mine, apps_call, platform_ls), what agents ask of one another (actor_tools.ts:
//                                  each AgentAPI call an agent may make -- actors_list, actors_new, actors_wait, ...),
//                                  and the offered apps' own, as MCP lists them: `<app>_<tool>`, each with the host's
//                                  `instance` argument but a tool with no response (one named as a tool of the
//                                  platform's left out)
//     instructions(cli, head)     what every agent is told of the apps (told.ts): the MCP server's `instructions`
//                                  (Claude Code adds them to its system prompt), and `galaxia apps`'s list. A "task"
//                                  app's own words are the agent's own instructions (`launchKit`), when it may use one
//                                  as it starts
//     call(actor, name, args)      a tool called by an actor: one of AG_TOOLS; galaxia_exec, a program whose every
//                                  call comes back here as the actor's (exec.ts: step 33); galaxia_running and
//                                  galaxia_kill, the actor's own programs (exec.ts's `running`, `kill`) and the
//                                  commands it started in its executor (its `running`, `stop`, called as the actor) --
//                                  the actor the call's, never one an argument names; a tool with no response
//                                  (1.13: Chat's chat_say), its arguments checked against its schema and answered
//                                  here, no app asked (`answerItself`); an agent call, asked of the agent service as
//                                  that actor (actor_tools.ts); else an app's, to the instance it may use (`resolve`)
//                                  -- then as apps/ calls any (asking relationships/' access again)
//     programTools(row)            what a program of the actor of `row` may call as it starts: `tools`' (but
//                                  galaxia_exec), and its executor's tools by name (but stop_agent, the agent layer's)
//     launchKit(session)           what a session's agent is given for them at launch (AgentAPI's Contributions: the
//                                  agent layer makes its harness's options of it): the MCP server -- and, for a harness
//                                  that takes none (Antigravity), instructions naming `galaxia apps` instead; the "task"
//                                  apps' instructions; and, for one asking `edit_guard`, the guard on its own edit
//                                  tools (an EDIT hook asking /api/apps/guard, which the agent layer runs); nothing if
//                                  no app is installed and no agent call is a tool; and, for an agent that has an
//                                  executor (step 23), where its machine tools go: `executor`, this server and its
//                                  executor's tools' prefix
//
// An EXECUTOR's tools (an app with the [executor] role: DESIGN.md, step 23) are offered to no agent by name -- left
// out of every list (`on`) -- and called only by the agent layer's translations of a harness's own machine tools, as
// tools of the agent's (`machine`): each to the window that runs the agent's machine tools, relationships/'
// serving.ts's executor rule -- and by a program of the agent's (galaxia.machine), as its own, the same way.
//
// `origin` (where the platform serves) is set by main.ts once it listens.
import crypto from "node:crypto";
import {
  agentToolName,
  ALL,
  findTool,
  INSTANCE_ARG,
  inputRefusal,
  toolMcp,
  toolName,
  told,
  type Manifest,
  type Tool,
} from "@galaxia/protocol";
import {
  actorOf,
  APPS_SERVER,
  channelsOf,
  coordinatesGroup,
  type AgentCall,
  type AgentToolsOffered,
  type AgentToolsParts,
  type LaunchKit,
  type ListedTool,
  type Row,
} from "../interfaces/agents.ts";
import type { Instance, ToolResult } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { textOf } from "../shared/text.ts";
import { LOCAL } from "../interfaces/machines.ts";
import { AG_TOOL_NAMES, AG_TOOLS, execDescription, gone, GROUP, instructions, paneOf, restarting } from "./told.ts";
import { APP_DISCOVERY, appSkill, CLI_SKILL, COORDINATION_DISCOVERY, COORDINATION_SKILL } from "./skills.ts";
import { APP_OWN, argumentsOf, inOrder, LONG, ownedBy, said, toolsOf } from "./actor_tools.ts";
import { Drain } from "./drain.ts";
import { Flights } from "./flights.ts";
import { identified } from "./identity.ts";
import { HIDDEN_MACHINE_TOOLS, afterAnswer, outputOf, resultText, sweepAnswered, tellAnswered } from "./running.ts";
import { TIMER, timerCall, timersOf, type Timers } from "./timer_host.ts";
import { described, EXEC, KILL, OUTPUT, Programs, RUNNING, type Caller, type ProgramTool } from "./exec.ts";
import { programRecorder } from "./exec_records.ts";
import { EXECUTOR } from "./executors.ts";
import { executorOpening } from "./starts.ts";
import { launchKit } from "./launch_kit.ts";
export { programRecords } from "./exec.ts"; // (main.ts's: a program's records, through the host's writer)

/** MCP's result of a text (ToolResult.text, .error). */
const text = (t: string): ToolResult => ({ content: [{ type: "text", text: t }], isError: false });
const failed = (t: string): ToolResult => ({ content: [{ type: "text", text: t }], isError: true });

export class AgentTools implements AgentToolsOffered {
  /** where the platform serves (http://127.0.0.1:<port>): "" until it listens */
  origin = "";
  private p: AgentToolsParts;
  /** (1.14) the app tool calls being answered now, by their ids: whose, to which app, what it did (flights.ts) */
  readonly flights = new Flights();
  /** (37.3a) the agents' own calls in flight, as the platform stops (drain.ts) */
  private readonly drains = new Drain();
  /** (33.6) the agents launched with their harness's own machine tools (`[agents] machine_tools = "native"`), by
   * channel: each as its MCP server's last request said (agent_routes.ts) -- agents/executors.ts reads it */
  readonly native = new Set<string>();
  /** the programs galaxia_exec runs (exec.ts) */
  readonly programs: Programs;
  /** (2026-12-10) the agents' status timers (galaxia_timer: timers.ts), kept beside the answered programs */
  readonly timers: Timers;

  constructor(
    parts: AgentToolsParts,
    programs: Programs = new Programs({
      jobs: parts.jobs,
      registry: parts.programsAt?.registry ?? null,
      platform: parts.programsAt?.platform,
    }),
  ) {
    this.p = parts;
    this.programs = programs;
    // (2026-12-09) the answered programs a previous run of this platform left running on, ended and told
    if (parts.programsAt !== undefined)
      void sweepAnswered(this.programs, this.p, (g, c, text, said) => tellAnswered(this.p, g, c, text, said));
    this.timers = timersOf(this, parts);
  }

  /** The apps an agent may be told of (apps/' forAgents): every app installed (found), the same for every group,
   * but the page's own, Galaxia's that give agents nothing, and the executors. By name. */
  on(): Manifest[] {
    return this.p.forAgents();
  }

  /** The apps found with the [executor] role, by name: whose tools run agents' machine tools (`machine`). */
  executors(): Manifest[] {
    return this.p.executors();
  }

  /** Whether `name` is an executor's tool (`<app>_<tool>`), for translations and direct MCP calls. */
  isMachine(name: string): boolean {
    return this.p.isExecutorTool(name);
  }

  /** (2026-12-10) Whether `name` is a tool of an app on: one an agent was given, whose app's last instance in its group
   * has closed since, is called still -- routed as any call, so one is opened for it -- not refused as gone. */
  isAppTool(name: string): boolean {
    return findTool(this.on(), name) !== null;
  }

  /** Where the machine tools of the session `s` go (its launch kit's `executor`): this server, and the tools' prefix
   * of its assigned executor's app (relationships/access/serving.ts). */
  async executor(s: Row): Promise<{ server: string; prefix: string; same_machine?: boolean } | null> {
    const window = await this.p.executorWindow?.(this.executors(), s);
    const app = window === undefined ? await this.p.executorApp(this.executors(), s) : (window?.app ?? null);
    if (app === null) return null;
    return {
      server: APPS_SERVER,
      prefix: toolName(app, ""),
      ...(window && this.sameMachine(s, window) ? { same_machine: true } : {}),
    };
  }

  /** (AgentAPI 11.10) Whether the executor window `window` is on the machine the run of the session `s` is on: the
   * home's own for both, or the one client for both (its row's `machine`, step 32.3c2) -- never one another Galaxia
   * instance runs. Its harness's own tools would then act on the same files and processes (`[agents] machine_tools =
   * "native"`, the agent layer's to read: DESIGN.md, "Step 33", 33.6). */
  sameMachine(s: Row, window: Instance): boolean {
    const of = (machine: unknown) => (typeof machine === "string" && machine && machine !== LOCAL ? machine : LOCAL);
    return of(window.machine) === of(s.machine) && !this.p.elsewhere?.(window.id);
  }

  /** What an agent is told of a call of a tool it isn't given now (told.ts). */
  gone(name: string): string {
    return gone(name, this.on());
  }

  /** The apps whose tools an agent of `gatherer` (any of `channels`) is given by name (relationships/' serving.ts:
   * each "group" app, each app for every agent, and each app with an instance open in the group; `head`, every one
   * on). */
  offered(gatherer: string, channels: readonly string[] = [], head = false): Promise<Manifest[]> {
    return this.p.offered(this.on(), gatherer, channels, head);
  }

  /** The AgentAPI calls an agent may make itself, as agent_api.json defines them (connections/services/'). */
  agentCalls(): AgentCall[] {
    return this.p.agentCalls().calls;
  }

  /** The agent call named `name`, if one is. */
  agentCall(name: string): AgentCall | undefined {
    return this.agentCalls().find((c) => c.name === name);
  }

  /** What agents ask of one another, as tools (actor_tools.ts): each agent call, as MCP lists it, where agents always
   * found it in the list -- (37.3b) one an app names as written (the galaxia app's actors_*, listed by it word for
   * word: test galaxia_app_tools) answered by that app (`callOf`), the platform's only where no such app is on. */
  actorTools(): ListedTool[] {
    return toolsOf(this.p.agentCalls());
  }

  /** The tools for the apps themselves, what agents ask of one another, and the tools of the apps an agent of
   * `gatherer` is given (`offered`) -- but one an app names as one of the platform's is -- as MCP lists them. */
  async tools(
    gatherer: string,
    channels: readonly string[] = [],
    head = false,
    skillNames: readonly string[] = [],
    direct = false,
    native = false,
  ): Promise<ListedTool[]> {
    const agents = this.actorTools();
    const taken = new Set([...AG_TOOLS.map((t) => t.name), ...agents.map((t) => t.name)]);
    const offered = (await this.offered(gatherer, channels, head))
      .filter((m) => !skillNames.includes(appSkill(m.name)))
      .flatMap((m) =>
        m.tools.map((t) => {
          const always = m.exact_tool_names && APP_OWN.includes(t.name); // (37.3c: words as agents always had them)
          return toolMcp(t, m.name, always ? "" : m.label, m.exact_tool_names, m.access === ALL) as ListedTool;
        }),
      )
      .filter((t) => !taken.has(t.name));
    const [inPlace, own] = inOrder(agents, offered); // (37.3c: the app's own watches where agents always found them)
    const skillBased = skillNames.includes(CLI_SKILL);
    const programs: readonly string[] = [EXEC, RUNNING, OUTPUT, KILL];
    const platform = direct || skillBased ? AG_TOOLS.filter((t) => programs.includes(t.name) !== direct) : AG_TOOLS;
    return [
      ...platform.map((t) =>
        t.name === EXEC && skillBased
          ? {
              ...t,
              description: [
                APP_DISCOVERY,
                skillNames.includes(COORDINATION_SKILL) ? COORDINATION_DISCOVERY : "",
                "Print results.",
              ]
                .filter(Boolean)
                .join(" "),
            }
          : t.name === EXEC && native
            ? { ...t, description: execDescription(false) } // (its harness's own machine tools: no galaxia.machine)
            : { ...t },
      ),
      ...(skillNames.includes(COORDINATION_SKILL) ? [] : inPlace),
      ...own,
    ];
  }

  /** What a program of the actor of `row` may call, as it starts (exec.ts's start): its tools as MCP lists them (but
   * galaxia_exec), each with its kind -- an app's with the app and the tool -- and its executor's tools by name (but
   * stop_agent), as its translations call them: the executor rule as a translation's call takes it (serving.ts's
   * `machine`) -- its own or its task's executor window, else the Local executor, opened at its folder on its first
   * call -- so a program reaches the executor its harness's translations would, one held or not yet. Its `run` takes a
   * `description` and a `waited_on` too, the platform's (exec.ts's OWN_ARGS: a command's line for the user, and
   * whether its agent waits on one it leaves running), never the executor's. */
  async programTools(row: Row, native = false): Promise<ProgramTool[]> {
    const gatherer = textOf(row.gatherer);
    const platform = AG_TOOLS.filter((t) => t.name !== EXEC).map((t) => ({ ...t, kind: "platform" as const }));
    const agents = this.actorTools().map((t) => ({ ...t, kind: "agent" as const }));
    const taken = new Set([...AG_TOOL_NAMES, ...agents.map((t) => t.name)]);
    const apps = (await this.offered(gatherer, channelsOf(row), coordinatesGroup(row))).flatMap((m) =>
      m.tools
        .map((t) => ({
          ...(toolMcp(t, m.name, m.label, m.exact_tool_names, m.access === ALL) as ListedTool),
          kind: "app" as const,
          app: m.name,
          tool: t.name,
        }))
        .filter((t) => !taken.has(t.name)),
    );
    // (`native`: an agent that keeps its harness's own machine tools -- its launch's word, agent_routes.ts -- has no
    // galaxia.machine: its files and commands are its own tools')
    return [...platform, ...agents, ...apps, ...(native ? [] : await this.machineTools(row))];
  }

  /** The executor's tools a program of the actor of `row` is given (`programTools`), and galaxia_running and
   * galaxia_kill call as it: its executor's by the executor rule as a translation's call takes it, else the Local one
   * where it has a folder. Direct MCP tools require an assigned executor and use its original schemas. */
  async machineTools(row: Row, direct = false): Promise<ProgramTool[]> {
    const executors = this.executors();
    const held = await this.p.executorApp(executors, row);
    const executor = held ?? (!direct && textOf(row.cwd) ? EXECUTOR : null);
    const own = executors.find((m) => m.name === executor);
    const describeRun = !direct;
    return (own === undefined ? [] : own.tools)
      .filter((t) => !HIDDEN_MACHINE_TOOLS.includes(t.name))
      .map((t) => ({
        name: toolName(executor as string, t.name),
        description: t.description,
        inputSchema:
          describeRun && t.name === "run" ? described(t.input_schema) : (t.input_schema as ListedTool["inputSchema"]),
        kind: "machine" as const,
        tool: t.name,
        ...(describeRun && t.name === "run" ? { described: true } : {}),
      }));
  }

  /** What every agent is told of the apps (told.ts): `cli`, with `galaxia apps`; `head`, for its coordinator. */
  instructions(cli = false, head = false, skillNames: readonly string[] = [], direct = false): string {
    return instructions(this.on(), cli, head, skillNames, direct);
  }

  async launchKit(given: Row): Promise<LaunchKit> {
    await executorOpening(String(given.session_id));
    return launchKit(this, this.p.marked(given));
  }

  // ---- a call

  /** The session an actor's id names (its own, or the one it was started under), marked as relationships/ keeps it
   * (`marked`: a lead, the actor it was), else AppError 404. */
  rowOf(rows: readonly Row[], actor: string): Row {
    const row = rows.find((r) => actor && (actor === r.session_id || actor === r.started_as));
    if (row === undefined) throw new AppError(`${actor || "(none)"}: not an actor this platform runs`, 404);
    return this.p.marked(row);
  }

  /** [app, tool, instance, the tool's own arguments] of a call by the actor of `row`: the window that serves it,
   * relationships/' serving.ts's to say (asked now). */
  resolve(
    row: Row,
    name: string,
    given: Record<string, unknown>,
  ): Promise<[string, string, Instance, Record<string, unknown>]> {
    return this.p.resolve(this.on(), row, name, given);
  }

  /** A tool called by an actor (its id): MCP's result, {content, isError} -- a refusal one too, for the agent to
   * read. `signal` aborted (its harness cancelled the call): an agent call cancelled at the agent service. */
  /** (37.3a) An agent's own call, as its MCP server and `galaxia` take it (agent_routes.ts): `call`, while the platform
   * takes calls; once it stops (`drain`), refused, never begun, saying to call again -- so a call is either answered or
   * not done, never cut halfway (a program's calls, of a call already in flight, go on). */
  async callOf(
    rows: readonly Row[],
    actor: string,
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
    token: string | null = null,
    mcpMetadata?: Record<string, unknown>,
    directMachine = false,
    native = false,
  ): Promise<ToolResult> {
    return this.drains.enter(name, () =>
      this.call(rows, actor, name, args, signal, { token, mcpMetadata, directMachine, native }),
    );
  }

  /** (37.3a) The platform stopping gracefully (main.ts's stop, before it stops listening): no new call of an agent's
   * taken (`callOf`); each long one in flight (an actors_wait) cut short and answered -- where each actor is, and to
   * call again (`askLong`); the rest given `ms` to finish, each answered as ever. */
  /** (37.3c) What a call refused before it began is told (interfaces/agents.ts). */
  restarting(name: string): string {
    return restarting(name);
  }

  async drain(ms?: number): Promise<void> {
    await this.drains.drain(ms);
  }

  /** `via`: (exec identity) the run token the agent's own call carried (its route's, checked there), and whether this
   * call is one its program makes -- whose executor `run` is given the agent's identity (`identified`). */
  async call(
    rows: readonly Row[],
    actor: string,
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
    via: {
      token?: string | null;
      program?: boolean;
      directMachine?: boolean;
      native?: boolean;
      mcpMetadata?: Record<string, unknown>;
    } = {},
  ): Promise<ToolResult> {
    let row: Row;
    let resolved: [string, string, Instance, Record<string, unknown>];
    try {
      row = this.rowOf(rows, actor);
      if (name === EXEC) {
        // a program: each call it makes comes back here as this actor's, routed and checked as its own; what it did
        // recorded in this actor's channel (exec.ts's EXEC_TYPES), as an app_call is, where it can be
        // -- each decided by the actor's row as it is THEN (`sessions` read again), never as it was when the program
        // started: a lead made ordinary meanwhile is otherwise an unmarked "coordinator", its group's every instance
        const { sessions } = this.p;
        const asActor: Caller = async (tool, given, cancel) =>
          this.call(sessions ? await sessions() : rows, actor, tool, given, cancel, {
            token: via.token,
            program: true,
          });
        const group = textOf(row.gatherer);
        const channel = String(row.session_id);
        const recorder = programRecorder(this.p, group, channel, row.harness, via.mcpMetadata);
        const tools = await this.programTools(row, via.native);
        const after = afterAnswer(this.p, group, channel);
        return await this.programs.run(actorOf(row), programArgs(args), tools, asActor, signal, recorder, after);
      }
      if (name === RUNNING) return await this.runningOf(rows, actor, row);
      if (name === OUTPUT) return await this.outputFor(rows, actor, row, args);
      if (name === KILL) return await this.killFor(rows, actor, row, args);
      if (name === TIMER) return await timerCall(this, rows, actor, row, args);
      const quiet = this.noResponse(name);
      if (quiet !== null) return await this.answerItself(row, name, ...quiet, args);
      const asked = this.agentCall(name); // (37.3b: the platform's where no app names it as written)
      if (asked !== undefined && !ownedBy(this.on()).has(name)) return await this.askAs(row, asked, args, signal);
      if (this.isMachine(name)) {
        const executors = this.executors();
        if (
          via.directMachine &&
          !executors.some((m) =>
            m.tools.some((t) => toolName(m.name, t.name) === name && !HIDDEN_MACHINE_TOOLS.includes(t.name)),
          )
        )
          throw new AppError(`${name}: no such tool of your executor`, 404);
        resolved = await this.p.machine(executors, row, name, args, via.directMachine);
        if (via.program || via.directMachine) resolved = identified(resolved, row, this.origin, via.token ?? null);
      } else {
        resolved = await this.resolve(row, name, args);
      }
    } catch (err) {
      if (err instanceof AppError) return failed(err.message);
      throw err;
    }
    return this.callApp(row, ...resolved, signal);
  }

  private callApp(
    row: Row,
    app: string,
    tool: string,
    inst: Instance,
    own: Record<string, unknown>,
    signal?: AbortSignal, // (2026-12-10: its harness cancelled the call -- the app told: interfaces/agents.ts's `call`)
  ): Promise<ToolResult> {
    const id = crypto.randomUUID(); // (1.14) the call's id while it is answered: what `coordinate` acts for (forCall)
    const caller = {
      channel: String(row.session_id),
      gatherer: String(row.gatherer),
      harness: (row.harness as string | undefined) ?? null,
      folder: textOf(row.cwd) || null,
      call: id,
    };
    const waits = this.on().some((m) => m.name === app && m.tools.some((t) => t.name === tool && t.waits));
    const answered = () => this.p.call(app, inst, tool, own, caller, coordinatesGroup(row), signal);
    return this.flights.run(id, row, app, tool, waits, answered, own); // (`own`: what it is for, flights.ts's `of`)
  }

  // ---- what runs, the agent's own (galaxia_running, galaxia_kill: exec.ts's module doc)

  /** galaxia_running for the actor `actor` (of `row`): its programs running now and the commands it started in its
   * executor that still run -> {programs, commands}, and `commands_unread` where its executor could not say. */
  private async runningOf(rows: readonly Row[], actor: string, row: Row): Promise<ToolResult> {
    const programs = this.programs.running(actorOf(row));
    const { commands, unread } = await this.commandsOf(rows, actor, row);
    const got = { programs, commands, ...(unread ? { commands_unread: unread } : {}) };
    return { content: [{ type: "text", text: JSON.stringify(got, null, 1) }], isError: false };
  }

  /** The commands the actor started in its executor that still run: its executor's `running`, called as the actor
   * (so the executor's own rule: the commands of the caller's channel alone). */
  async commandsOf(
    rows: readonly Row[],
    actor: string,
    row: Row,
  ): Promise<{ commands: Record<string, unknown>[]; unread: string }> {
    const listing = (await this.machineTools(row)).find((t) => t.tool === "running");
    if (listing === undefined) return { commands: [], unread: "no executor runs commands for you" };
    const got = await this.call(rows, actor, listing.name, {});
    const text = resultText(got);
    if (got.isError) return { commands: [], unread: text };
    try {
      const listed = (JSON.parse(text) as { commands?: unknown }).commands;
      return { commands: Array.isArray(listed) ? (listed as Record<string, unknown>[]) : [], unread: "" };
    } catch {
      return { commands: [], unread: "its executor's answer was not JSON" };
    }
  }

  /** (2026-12-09) galaxia_output for the actor `actor` (of `row`): its program's, else its command's (running.ts's
   * `outputOf`). */
  private async outputFor(rows: readonly Row[], actor: string, row: Row, args: Record<string, unknown>) {
    const reading = async () => (await this.machineTools(row)).find((t) => t.tool === "output");
    return outputOf(this.programs, actorOf(row), args, reading, (name, given) => this.call(rows, actor, name, given));
  }

  /** galaxia_kill for the actor `actor` (of `row`): its program `id` stopped as Esc stops one (exec.ts's `kill`), else
   * its command `id` -- one its executor's `running` lists for it -- stopped with the executor's `stop`; another's,
   * or none, refused alike. */
  private async killFor(
    rows: readonly Row[],
    actor: string,
    row: Row,
    args: Record<string, unknown>,
  ): Promise<ToolResult> {
    const id = typeof args.id === "string" ? args.id.trim() : "";
    if (!id) return failed(`${KILL}: \`id\`, a program's or a command's, as ${RUNNING} lists it`);
    const done = (got: Record<string, unknown>): ToolResult => ({
      content: [{ type: "text", text: JSON.stringify(got) }],
      isError: false,
    });
    const program = await this.programs.kill(actorOf(row), id);
    if (program !== null) return done(program ? { id, stopped: "program" } : { id, stopping: "program" });
    const { commands, unread } = await this.commandsOf(rows, actor, row);
    if (commands.some((c) => c.id === id)) {
      const stopping = (await this.machineTools(row)).find((t) => t.tool === "stop");
      if (stopping === undefined) return failed(`${KILL}: ${id}: your executor stops no command`);
      const got = await this.call(rows, actor, stopping.name, { id });
      if (got.isError) return got;
      let code: unknown = null;
      try {
        code = (JSON.parse(resultText(got)) as { code?: unknown }).code ?? null;
      } catch {
        // (its answer said as it is: the command stopped all the same)
      }
      return done({ id, stopped: "command", code });
    }
    return failed(
      `${KILL}: ${id}: no program or command of yours runs with that id` +
        (unread ? ` (your commands could not be read: ${unread})` : "") +
        ` -- ${RUNNING} lists them`,
    );
  }

  // ---- (1.14) what an app answering an agent's own tools asks for it (the system capability `coordinate`: for_apps.ts)

  /** The row of the agent whose call of a tool of app `app`, with the id `id`, is being answered now -- what the
   * `coordinate` calls act for: never an agent the app names, nor one whose call is over. AppError (403) else. */
  forCall(id: string, app: string): Row {
    return this.flights.forCall(id, app);
  }

  /** (37.3b) What the app did for its call `id` (flights.ts's `began`). */
  began(id: string, app: string, what: { passed?: Promise<ToolResult>; effect?: boolean }): void {
    this.flights.began(id, app, what);
  }

  /** What the agent of `row` is told of the apps, for its apps_list and apps_help: every app agents are told of
   * (`on`), as each is listed, and those whose tools it is given by name (`offered`). */
  async told(row: Row): Promise<Record<string, unknown>> {
    const head = coordinatesGroup(row);
    const offered = await this.offered(textOf(row.gatherer), channelsOf(row), head);
    return {
      apps: this.on().map((m) => ({
        name: m.name,
        label: m.label,
        description: m.description,
        access: m.access,
        agent: { offered: !!m.agent?.offered },
        exact_tool_names: !!m.exact_tool_names,
        told: told(m), // (what agents are told of it: its instructions, how to link to it)
        tools: m.tools.map((t) => ({
          name: t.name,
          as: agentToolName(m, t), // (its name as agents see it)
          description: t.description,
          input_schema: t.input_schema,
          respond: t.respond !== false,
        })),
      })),
      offered: offered.map((m) => m.name),
      coordinator: head,
    };
  }

  /** The instances the agent of `row` may use now, for its apps_mine: each with why, who else is in its task and its
   * pane's link (an app with a panel's; else null); the apps every agent of its group may use (by label). */
  async usableOf(row: Row): Promise<Record<string, unknown>> {
    const listed = new Set(this.on().map((m) => m.name)); // (an executor's window: no agent's to call by name)
    const mine = (await this.p.usable(row)).filter(([i]) => listed.has(i.app));
    const known = this.p.tasks(String(row.gatherer));
    const channels = channelsOf(row);
    return {
      coordinator: coordinatesGroup(row),
      group_apps: this.on().flatMap((m) => (m.access === GROUP ? [m.label] : [])),
      instances: mine.map(([i, w]) => {
        const tid = known.tasked[APP + i.id];
        const others =
          tid !== undefined
            ? Object.entries(known.tasked)
                .filter(([c, t]) => t === tid && !c.startsWith(APP) && !channels.includes(c))
                .map(([c]) => c)
            : [];
        const link = paneOf(this.on(), i);
        return { id: i.id, app: i.app, name: i.name, folder: i.folder, shown: this.p.shown(i), why: w, others, link };
      }),
    };
  }

  /** The tool `tool` called as the agent of `row` would call it itself, for its apps_call: routed and checked as its
   * own. Refused: galaxia_exec (no app runs a program as an agent) and a tool of the asking app's own (`app`). */
  async callAs(row: Row, app: string, tool: string, args: Record<string, unknown>, signal?: AbortSignal) {
    if (tool === EXEC) throw new AppError(`${tool}: a program is its agent's to run, not an app's`, 403);
    const found = findTool(this.on(), tool);
    if (found !== null && found[0].name === app)
      throw new AppError(`${tool}: ${found[0].label}'s own tool -- an app does not call itself as an agent`, 403);
    return this.call([row], actorOf(row), tool, args, signal);
  }

  /** (37.3a) The agent call `op` asked as the agent of `row` (`askAs`): coordinate's actors.call_as. */
  async asAgent(row: Row, op: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<ToolResult> {
    const call = this.agentCall(op);
    if (call === undefined) throw new AppError(`${op}: no such agent call`, 404);
    return this.askAs(row, call, args, signal);
  }

  /** (37.3a) The agent service asked as the platform: what coordinate's watch and subagent calls ask of it. */
  askService(op: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
    return this.p.ask(op, args, signal);
  }

  /** An agent call by the actor of `row` (actor_tools.ts): asked of the agent service as that actor, its answer the
   * text the model reads; the agent layer's refusal the tool's error, in its words; cancelled there once `signal` is
   * aborted (an actors_wait then ends). */
  private async askAs(
    row: Row,
    call: AgentCall,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<ToolResult> {
    const [asked, cut] = argumentsOf(call, args, String(row.session_id));
    const bound = LONG[call.name];
    if (bound !== undefined)
      return this.drains.long((op, a, s) => this.p.ask(op, a, s), call.name, asked, cut, bound, signal);
    let answer: unknown;
    try {
      answer = await this.p.ask(call.name, asked, signal);
    } catch (err) {
      const e = err as { kind?: unknown; message?: unknown };
      if (typeof e?.kind !== "string") throw err; // (not the agent layer's word: the gateway's own error)
      return failed(String(e.message || e.kind));
    }
    return text(said(call, answer, cut));
  }

  /** (1.13) [the app, the tool] of `name` where it is a tool with no response (its manifest's `respond` false), of an
   * app agents are told of; else null. */
  noResponse(name: string): [Manifest, Tool] | null {
    const found = findTool(this.on(), name);
    return found !== null && found[1].respond === false ? found : null;
  }

  /** (1.13) A call of a tool with no response by the actor of `row`, answered here: no app's backend or panel answers
   * it -- the app learns of the call from the actor's records (Chat: a chat_say call is the agent's message). Refused,
   * as a call of the app's own would be, where the actor may not use the app (a "task" app none of whose instances is
   * its now); refused, in a few words, where its arguments are not what the tool's schema says; else the tool's reply.
   * The host's `instance`, if given, is no one's to read. */
  private async answerItself(
    row: Row,
    name: string,
    m: Manifest,
    t: Tool,
    given: Record<string, unknown>,
  ): Promise<ToolResult> {
    const everyone = m.access === GROUP || m.access === ALL || coordinatesGroup(row);
    if (!everyone && !(await this.offered(textOf(row.gatherer), channelsOf(row))).some((x) => x.name === m.name))
      throw new AppError(`${name}: ${m.label}'s, and none is open in your group`, 403);
    const args = { ...given };
    delete args[INSTANCE_ARG];
    const wrong = inputRefusal(t.input_schema, args);
    return wrong === null ? text(t.reply) : failed(`${name}: ${wrong}`);
  }

  /** What `galaxia apps` shows an actor: its gatherer's apps it is given, each with its tools and instructions, the
   * instances of each it may use now (`usable`) -- and every app installed, as apps_list says it (`installed`). */
  async listed(rows: readonly Row[], actor: string): Promise<Record<string, unknown>> {
    const row = this.rowOf(rows, actor);
    const head = coordinatesGroup(row);
    const mine = new Map<string, Record<string, unknown>[]>();
    for (const [i, w] of await this.p.usable(row)) {
      if (!mine.has(i.app)) mine.set(i.app, []);
      (mine.get(i.app) as Record<string, unknown>[]).push({
        id: i.id,
        name: i.name,
        title: i.title,
        folder: i.folder,
        why: w,
      });
    }
    const channels = channelsOf(row);
    const g = String(row.gatherer);
    return {
      gatherer: row.gatherer,
      instructions: this.instructions(true, head),
      // (apps_list's words: the galaxia app's, step 37.2)
      installed: textOf(((await this.call(rows, actor, "apps_list", {})).content[0] as { text?: unknown })?.text),
      apps: (await this.offered(g, channels, head)).map((m) => ({
        name: m.name,
        label: m.label,
        access: m.access,
        tools: m.tools.map((t) => toolMcp(t, m.name, "", m.exact_tool_names, m.access === ALL)),
        usable: mine.get(m.name) ?? [],
      })),
    };
  }
}

/** An app's instance as an item of a task (tasks.py's app_item): "app:<its id>". */
const APP = "app:";

/** galaxia_exec's arguments as its program takes them: the program given as `program` (a name a model reaches for in
 * place of `code`, seen in a Codex run) taken as `code` where `code` is not given. */
export function programArgs(args: Record<string, unknown>): Record<string, unknown> {
  if (typeof args.code === "string" || typeof args.program !== "string") return { ...args };
  const { program, ...rest } = args;
  return { ...rest, code: program };
}

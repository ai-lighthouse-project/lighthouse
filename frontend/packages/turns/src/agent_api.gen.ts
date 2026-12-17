// agent_api 11.14's types, as its answers carry them in JSON: GENERATED from lighthouse/agents/protocols/agent_api.json
// by `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).
// Each record an interface of its fields: one that may be left out optional (`?`), one that may be null
// `| null`; an enum its values; a union of records its members, each naming itself by its `tag`.

/** an agent's stable Lighthouse channel id */
export type AgentId = string;

/** a harness's name: "claude", "codex", "antigravity", "pi", "opencode", or one of the user's own their settings name
 * (the agent layer's model's HarnessName)
 */
export type HarnessName = string;

/** a point in the `changes` feed; every command answers the one its effect appears at */
export type Version = number;

/** What an agent is doing. Only what the agent layer knows: whether the person has seen a finished turn (Finished) or
 * kept the agent for later (Saved) is the application layer's to add.
 */
export type StatusCode = "starting" | "running" | "background" | "asking" | "idle" | "stopped" | "failed" | "error" | "closed";

/** What holds an agent's process. */
export type Driver = "terminal" | "headless";

/** How much of its model's context an agent's conversation takes: its tokens, of the model's limit. */
export interface ContextSize {
  tokens: number;
  limit: number | null;
}

/** An agent as a list shows it. */
export interface AgentSummary {
  agent: AgentId;
  group: string;
  name: string | null;
  harness: string | null;
  model: string | null;
  cwd: string | null;
  role: string | null;
  created: number | null;
  status: StatusCode;
  last_activity: number | null;
  recap: string | null;
}

/** What the terminal the platform runs for an agent shows (`AgentNow`'s): whether it has one open, the dialog its screen
 * shows that no hook reported (its driver's, as seen: title, question, lines, options, cursor, menu, since), what its
 * message box shows since a key that stops a turn was typed (harness_kit's Box: "empty", "holds"; None: not known, or
 * no such key the last typed), when that key, and any key, were last typed there, and when an answer from the page was
 * last typed into it (a question's, a permission's, a plan's, a dialog's or a panel's: the home's `answer`).
 */
export interface AgentTerminal {
  open: boolean;
  shown: Shown | null;
  box: string | null;
  stopped_at: number | null;
  typed: number | null;
  /** (11.12) when an answer from the page was last typed into it (the home's `answer`) */
  answered: number | null;
}

/** (step 30) One item of an agent's own list of what it plans to do, as its task tools left it (Claude Code's
 * TaskCreate, TaskUpdate, TodoWrite; Codex's update_plan): its `id`, what it is (`text`), what the agent says as it
 * does it (`active_form`), its `status` ("pending", "in_progress", "completed").
 */
export interface TodoItem {
  id: string;
  text: string;
  active_form: string | null;
  status: string;
}

/** What is an agent's now and not an event: its status in the page's words and its state's own code, how its turn
 * stopped or was cut off, what it waits on the person for, its tasks that run, what Esc took back -- the reducer's, at
 * the version it was at (`v`), with its context's size and its recap -- and the runtime's: its queue for the agent's
 * terminal, the sends from Chat as each came, when its process ended, and what its terminal shows. `agent_now` answers
 * it as the home lists the agent (knowledge's home.py `now_of`): its state read with the runtime's row and what is seen
 * of its process and terminal (step.py's `as_read`), the one the Sidebar shows; `state` and the `changes` feed, of its
 * state alone (knowledge's status.py `now_of_state`): of the log, at the state's version, the runtime's fields empty.
 * (step 30) `todos`: its own list of what it plans to do, and `todos_at`, when it last changed.
 */
export interface AgentNow {
  agent: AgentId;
  group: string;
  /** the page's word: running, background, asking, idle, error, closed (model/status.py's WORDS) */
  status: string;
  /** the state's own */
  code: StatusCode;
  turn_over: boolean;
  /** at work, or a build running for it */
  running: boolean;
  /** how its turn stopped short: {kind (interrupted, error), at, text, status} */
  stopped: StoppedNow | null;
  /** how its turn was cut off: "esc", "closed" (the state's `stopped`) */
  cut_off: string | null;
  /** when its newest call was hung up on (Esc), as its turn ran */
  cut: number | null;
  /** how its harness's record says the turn stopped, where that ended it: {how, at, error, status} */
  stop: TurnStop | null;
  failing: FailingNow | null;
  asking: AskView | null;
  background: TaskRunning[];
  /** the message Esc took back into its harness's box: {text, at, since} */
  taken_back: TakenBackNow | null;
  /** the runtime's queue for its terminal */
  queued: string[];
  /** the messages sent from Chat, as the runtime had each: {cid, text, at} */
  sent: SentShown[];
  /** (10.36) the messages the runtime took and never gave its harness, the newest ten, until the user's next message:
   * {cid, text, at, why}
   */
  unsent: UnsentShown[];
  /** (11.14) what the messages the runtime holds for its terminal wait for, once they have waited a while: the tools its
   * run was started with, by name (None: nothing held, or not for long)
   */
  waiting_for: string | null;
  /** (11.14) its run was started while this machine's server was not reached, and given none of the application's tools:
   * its harness's own alone, until it is started again
   */
  native_only: boolean;
  /** when the runtime's process for it last ended (0: never) */
  ended: number;
  terminal: AgentTerminal;
  /** the harness it runs on, as its calls named it (None: none named) */
  harness: string | null;
  /** its harness puts a message Esc stopped before any of its answer back in its box (harness_kit's esc_takes_back) */
  esc_takes_back: boolean;
  /** the messages its harness holds for its turn's end go with its process (harness_kit's queue_ends_with_process) */
  queue_ends_with_process: boolean;
  /** the version its state was at, in the `changes` feed (0: its state not read) */
  v: Version;
  /** the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader
   * of its events holds a status beside the events up to this row, never ahead of or behind them
   */
  as_of: number;
  /** how much of its model's context its conversation takes */
  context: ContextSize;
  /** what its harness last said it did while the user was away, cut to a line (its state's) */
  recap: string | null;
  /** (step 30) its own list of what it plans to do, as its task tools left it */
  todos: TodoItem[];
  /** (step 30) when its list last changed (None: never) */
  todos_at: number | null;
}

/** A harness an agent can run on here (`harnesses`): one the home can start -- ag's config.toml has an entry for it
 * whose command is on the PATH.
 */
export interface Harness {
  /** what StartSpec's `harness` names it */
  name: string;
  /** what the user calls it */
  label: string;
  /** the one an agent starts on when its StartSpec names none (""): the home's [start] harness where it runs here, else
   * Claude Code where it runs, else the first that runs (10.3)
   */
  default: boolean;
  /** it runs in a terminal here, its own screen */
  terminal: boolean;
  /** it has a headless mode (Driver.HEADLESS) */
  headless: boolean;
}

/** A tool server the application gives the agents it starts: an MCP server, or, for a harness that takes none, what its
 * agent is told instead.
 */
export interface ToolServer {
  name: string;
  /** an MCP server; the agent layer adds the agent's token to its calls */
  url: string;
  /** what an agent whose harness takes no MCP server is told instead: how to reach the same tools another way (its
   * shell's commands)
   */
  instead: string;
}

/** Where an agent's machine tools go (DESIGN.md, "Step 23"): its executor app's tools -- commands, files, search, ports
 * -- reached through one of its tool servers, as any app's tools are. Its harness runs none of its own: the agent layer
 * starts it without them and translates its calls to these.
 */
export interface Executor {
  /** the tool server (Contributions' `tools`, by name) its calls go through */
  server: string;
  /** what the executor's tools' names begin with there ("executor_": executor_run, executor_read, ...) */
  prefix: string;
  /** (11.10) the executor is on the machine the agent's run is on, so its harness's own tools would act on the same
   * files and processes (`[agents] machine_tools = "native"` keeps them then)
   */
  same_machine: boolean;
}

/** What an agent's harness runs at a point of its own (`when`): a url asked, or a command run, with what the harness
 * says of it -- an edit's guard (contributions.py's EDIT), which may refuse the edit.
 */
export interface Hook {
  /** e.g. "pre_tool_use"; "edit" (contributions.py's EDIT) */
  when: string;
  /** called with what the harness says of it (an edit's: contributions.py) */
  url: string;
  /** or run, what the harness says of it on its stdin (an edit's guard, which may refuse the edit) */
  command: string;
}

/** A poller the application gives ag for a group: its name, the class ag loads, its arguments. */
export interface PollerSpec {
  name: string;
  /** "package.module:Class", loaded as ag loads its plugins */
  module: string;
  args: Record<string, Json>;
}

/** What the application layer gives the agents it starts: its tools, its hooks, what their instructions say of it, its
 * pollers for ag, and where their machine tools go.
 */
export interface Contributions {
  tools: ToolServer[];
  hooks: Hook[];
  instructions: string;
  pollers: PollerSpec[];
  /** none: the harness runs its own machine tools */
  executor: Executor | null;
  /** skill folder names and their SKILL.md text, for harnesses that can load them for this run */
  skills: Record<string, string>;
  /** launch instructions with guidance already supplied as skills omitted */
  skill_instructions: string | null;
}

/** How to start an agent: its group, folder and harness, its model and name, how it runs, its first message, its role (a
 * coordinator, whose scope is then set: `set_scope`), and what it is given.
 */
export interface StartSpec {
  group: string;
  cwd: string;
  /** "": the home's default (Harness's `default`: [start] harness, 10.3); none given, Claude Code */
  harness: HarnessName;
  model: string | null;
  name: string | null;
  permission_mode: string;
  driver: Driver;
  message: string | null;
  /** COORDINATOR (its scope then the application's to set: `set_scope`), or none -- an app's own agent is the platform's
   * to record, no role here
   */
  role: string | null;
  /** in a group of its own from its start, run under `group` */
  alone: boolean;
  /** (10.21, step 32.3c2) the client its runs run on -- a machine machines.list names, with a window and its endpoints,
   * on the server's commit -- its `cwd` a path there; none (or "local"): the home, as before. Claude Code and Codex
   * alone; refused, in plain words, where it can't run there
   */
  machine: string | null;
  contributions: Contributions | null;
  /** (11.6) a coordinator reservation's UUID, shared between platforms. A retry creates or returns the same coordinator
   * session.
   */
  reserved_id: string | null;
}

/** What `start` answers: the new agent, the version it appears at, and whether its harness can give its machine tools to
 * an executor.
 */
export interface Started {
  agent: AgentId;
  v: Version;
  /** (10.3) its harness has a machine part (DESIGN.md, step 23: Claude Code, Codex): its commands and edits can run in
   * an executor, which the platform opens for it as it starts (step 25)
   */
  machine: boolean;
}

/** What `send` answers: the version the message appears at, and whether it waits for the agent's turn to end. */
export interface Sent {
  v: Version;
  /** waiting for the agent's turn to end */
  queued: boolean;
}

/** What `rename` answers: the name as kept, and what came of it in the harness's own store and terminal. */
export interface Renamed {
  v: Version;
  /** the name as it is kept: one line, its spaces single */
  name: string;
  /** what was done in the harness's own store, in a few words */
  store: string | null;
  /** why it was not given there */
  error: string | null;
  /** held for its terminal, typed there once its turn is over */
  terminal: boolean;
}

/** What `run_of` answers: as whom the platform carries a call made for an agent. */
export interface RunOf {
  /** the agent the call is made as: the actor it named */
  agent: AgentId;
  /** whether its run's token showed it that agent's run (false: no token, taken as said -- a run on the old rule: since
   * 10.19, one live when the agent service first started on 10.19's code, until it is started again with a token or
   * ends; `old_rule` lists them)
   */
  proven: boolean;
}

/** (10.19, step 32.3a) A run still on the old rule, or listed because it could not be started again with a token
 * (execution/runtime/old_rule.py): what `old_rule` answers, for the user to act on.
 */
export interface OldRuleRun {
  /** the agent: its session's id (a run outside the agent service: its harness's own id) */
  agent: AgentId;
  /** its group, as the home listed it then */
  group: string;
  /** waiting: its run is started again with a token once its turn is over (answered as said meanwhile); kept: a run the
   * agent service did not start, which keeps the old rule until it ends; failed: put away to be given a token, but its
   * terminal did not start again, or ended as it started (no run of it is live: its next message or terminal starts
   * one, with a token, or says why it can't); starting: its terminal started again with a token, not ready yet; asking:
   * started again with a token, at a menu or a dialog its harness shows as it starts (waiting on the user in its
   * terminal: `why` says what it shows), or not ready long after it started; stored (32.3c0): launched between 32.2b
   * and 32.3b1, its harness sending no token to the relay's executor routes (its registration holds it), started again
   * once its turn is over, as a waiting one is (not answered as said: it has a token)
   */
  state: string;
  /** when it was listed, or its state last changed (UTC, ISO) */
  since: string;
  /** why, in plain words (kept, failed): what the user can do */
  why: string;
}

/** What `set_model` answers: the version, and what ag says the model now runs on. */
export interface ModelSet {
  v: Version;
  /** what ag says the model now runs on, in its words */
  said: string;
}

/** One change in the `changes` feed: a record of a kind (an agent, a group, a job) set or deleted, at a version. */
export interface Change {
  v: Version;
  /** "agent", "group", "job" */
  kind: string;
  id: string;
  /** what it is now: an agent's, its AgentNow */
  set: Record<string, unknown>;
  deleted: boolean;
}

/** One event of ag's log: its row, type, time, the agent whose channel it is in, its text and payload, and the
 * properties ag keeps beside it -- and, as `events` answers it, a conversation's event as its harness's rules read it
 * (`parts`) and where its bodies were cut (`cut`).
 */
export interface Event {
  row: number;
  type: string;
  at: number | null;
  agent: AgentId | null;
  text: string | null;
  payload: Json;
  /** kept beside it by ag: its channel, an app's own, ... */
  properties: Record<string, Json>;
  /** a conversation's event as its harness's rules read it (knowledge's parts.py `parts`): each {kind: text, thinking,
   * call, result or note, ...}; none for a record, or where not read (`app_events`)
   */
  parts: Part[];
  /** where `events` cut its bodies to a preview: fetched whole by `event_body` */
  cut: Cut[];
}

/** Where `events` cut a body of an event to its preview: its path in the event (keys and indexes: ["parts", 3, "text"]),
 * its whole size (a string's characters, a list's items) and how much of it was kept. `event_body` answers it whole.
 */
export interface Cut {
  path: Json[];
  size: number;
  kept: number;
}

/** An event of the agent's ag withdrew: stored for a model call hung up on (Esc) and not sent again -- in no context
 * since. `read`: the call's read (None: not known); `at`: when.
 */
export interface Withdrawn {
  row: number;
  read: number | null;
  at: number | null;
}

/** One model call of the agent's, as ag's read log has it: its id, when ag read its context, and the row of the event it
 * answered (the newest it carried).
 */
export interface Read {
  id: number;
  at: number | null;
  row: number | null;
}

/** A text of an event a page sent once (`events`' `spans`): sent empty at its `path` in the event of row `row` (keys and
 * indexes, as a Cut's), its value the event's longest string's -- at `within` -- from `start` to `end`, in UTF-16 code
 * units (a JavaScript string's: @lighthouse/turns' spans.ts puts it back).
 */
export interface Span {
  row: number;
  path: Json[];
  within: Json[];
  start: number;
  end: number;
}

/** A page of an agent's events (`events`): those from row `first` on, oldest first; `next` the cursor -- every event of
 * the agent from `first` to it is in this page -- and `more` whether more came before the page's end (past its limit:
 * read on from `next`); `newest` the database's newest row when it was read, which bounds it; `remade` a database with
 * fewer rows than the cursor (made again: read it from its start). With them what changes in place, whole: the agent's
 * events withdrawn now; and its model calls after the read cursor asked (`reads_next` the cursor on, `reads_more` more
 * past the limit); and, asked for (`spans`), where it sent a text once (each a Span). Asked for a turn as drawn
 * (`tail`): its events drawn whole in `events` -- its start, its newest conversation events, every result's call among
 * them, its persistent messages and its last message -- and the rest of the turn's conversation outlined (`outline`:
 * {types, names, ids, senders, events}, each event [row, its type's index, at, the properties the passes read (0:
 * none), its parts' outlines], every text a digest, a part's call name, call id and sender an index into the tables
 * beside them -- step 36's A2), `tail_from` the first row of its newest, `turn_count` the turns up to it; asked for
 * (`openings`), each turn's start (an Opening) -- and with a turn as drawn, the user messages before it that open none
 * (`others`: each [row, at, kind, words], the user's own and those withdrawn whole, the rest a digest -- step 36's
 * (B)).
 */
export interface EventPage {
  events: Event[];
  first: number;
  next: number;
  more: boolean;
  newest: number;
  remade: boolean;
  withdrawn: Withdrawn[];
  reads: Read[];
  reads_next: number;
  reads_more: boolean;
  spans: Span[];
  outline: Json | null;
  tail_from: number | null;
  turn_count: number | null;
  openings: Opening[] | null;
  others: Json | null;
  source: string | null;
}

/** A change rung on the agent layer's hub (the `rings` feed): of `group` (None: of any), for `agent` (None: of any of
 * its agents), `what` it was -- "list" (what the list shows besides its agents' records), "file" (a group's files),
 * what ag wrote ("events", "counts", ...), or "" (the agent layer's own) -- at version `v`.
 */
export interface Ring {
  v: Version;
  group: string | null;
  agent: AgentId | null;
  what: string;
}

/** Whom a coordinator agent coordinates: every agent of the home's groups (`all`), the agents of some groups (`groups`),
 * some agents (`agents`, by id) -- `label` the application's name for it, which agents are told.
 */
export interface Scope {
  all: boolean;
  groups: string[];
  agents: AgentId[];
  label: string;
}

/** A coordinator agent whose scope covers an agent (`covering`): its id and its scope. */
export interface Covering {
  coordinator: AgentId;
  scope: Scope;
}

/** An app the application runs. */
export interface App {
  /** what an agent's role and `ag actors new --<name>` call it */
  name: string;
  /** what the user calls it (its manifest's label) */
  label: string;
  /** it starts an agent of its own: one `ag actors new --<name>` may ask for */
  starts_agent: boolean;
  /** what it is, in its own words (its manifest's description): `ag actors apps` */
  about: string;
}

/** One opened copy of an app, in a group. */
export interface AppInstance {
  id: string;
  /** the app's name */
  app: string;
  /** what the user named it, else its own title ("" none) */
  title: string;
  /** what it works on, where it has one */
  directory: string | null;
  /** as an agent reads it: its app's label, its name and its id */
  shown: string;
  /** who may use it, as agents are told ("the agents in its task") */
  used_by: string;
  /** a group has one at most: it is the group's, and stays with it */
  one_per_group: boolean;
  /** the agents the app started for it (its own: the platform's app host's record), which go with it when it moves
   * between groups, and it with them
   */
  own_agents: AgentId[];
}

/** A new instance of an app, and the agent it started to work with it. */
export interface AppAgent {
  /** the agent's id: its session's */
  agent: string;
  /** the instance's id */
  instance: string;
  /** what the instance works on */
  directory: string | null;
}

/** A new group, made after what the user called it (a folder made a group of its own, or one made on the list): `group`
 * its name as ag took it, `title` what the user called it -- the same, where ag took that.
 */
export interface GroupMade {
  tag: "group_made";
  group: string;
  title: string;
}

/** Agents moved from the group `source` into `group`: by a move, a folder made a group of its own, an agent taken out of
 * every group (`group` its group of one, "self:<channel>") or back. The rest of each one's task went with it, and the
 * apps of its task or folder. Told once ag's records and the agent layer's own rows have them in `group`.
 */
export interface AgentsMoved {
  tag: "agents_moved";
  source: string;
  group: string;
  /** all that moved: agents by channel, app instances as "app:<id>" (none closed) */
  items: string[];
  /** the agents among them */
  agents: string[];
  /** the app instances that went with them, `group`'s now (by id) */
  apps: string[];
  /** instances not moved but closed, each for `group`'s own one of its app (a group has one at most): {closed: kept} --
   * the agents that moved and used the closed one work with the kept one from now on
   */
  replaced: Record<string, string>;
}

/** The group `source` merged into `group`: every agent of it `group`'s, its apps moved or closed for `group`'s own one
 * (`replaced`, as AgentsMoved's), and `source` gone from the list.
 */
export interface GroupMerged {
  tag: "group_merged";
  source: string;
  group: string;
  agents: string[];
  apps: string[];
  replaced: Record<string, string>;
}

/** what a change of groups did, told with the application's `groups_changed`: one of these, each naming itself by its
 * tag
 */
export type GroupChange = GroupMade | AgentsMoved | GroupMerged;

/** a JSON value of any kind, as it was stored or given: an event's payload, a tool call's input, a body cut from an
 * event
 */
export type Json = unknown;

/** An agent's name (knowledge's agents.py `names_of`): the reader's (`by` "user"), else its harness's own, or the
 * platform's.
 */
export interface Name {
  text: string;
  by: string | null;
}

/** What its harness said it did while the user was away (its recap), cut to a line. */
export interface Recap {
  text: string;
  at: number | null;
}

/** The process that has its session open (ag's launcher, its calls). */
export interface Holder {
  pid: number;
  by: string | null;
  /** the platform's own terminal, or a process under it */
  platform?: boolean;
}

/** An option of a question, as its harness recorded it. */
export interface AskOption {
  label: string | null;
  description: string | null;
}

/** A question of an ask: its title, words, whether several options may be picked, the options. */
export interface AskQuestion {
  id: unknown;
  header: string | null;
  question: string | null;
  multiSelect: boolean;
  options: AskOption[];
}

/** What an agent waits on the user for, for the page (knowledge's status.py `ask_view`, `shown_ask`): a question or
 * questions, a plan to approve, a permission before a tool runs (the call as its harness shows it), or a dialog only
 * its terminal's screen shows (a menu as it starts, or a permission no hook reported), with its options as the screen
 * lists them.
 */
export interface AskView {
  /** what an answer names it by: a permission's own key, else the call's */
  id: string | null;
  /** question, plan, permission, dialog */
  kind: string;
  /** whose dialog answers it */
  harness: string | null;
  /** asked as it goes on working: its turn does not wait on the answer */
  async: boolean;
  /** when it asked */
  at: number | null;
  call: string | null;
  /** a question's */
  questions?: AskQuestion[];
  /** a plan's */
  plan?: string | null;
  /** a permission's call: its tool, what it is for, its input and how its harness shows the call */
  tool?: string;
  said?: string;
  input?: Record<string, unknown>;
  view?: Record<string, unknown>;
  /** the subagent asking; None: the session */
  agent?: unknown;
  /** a dialog's: its title, lines and options, the one its cursor is on; a menu shown as it starts; the options its
   * harness ends after to update itself
   */
  title?: string;
  lines?: string[];
  options?: string[];
  cursor?: number | null;
  menu?: boolean;
  restarts?: number[];
  /** a panel made on the fly for a screen no rule of its harness knows (the runtime's panels.py): its `options` as the
   * model read them, `details` a line about each, `field` the label of words it asks for (`secret`: not shown as
   * typed); neither options nor field: asked, but too much for a panel
   */
  panel?: boolean;
  details?: string[];
  field?: string | null;
  secret?: boolean;
}

/** The last answer typed from the page to what an agent asked, as the runtime says it (the model's Answered's `said`):
 * the call answered, the answer in a few words, what its harness's result for the call will hold, when; and once a
 * permission's dialog was seen closed, when.
 */
export interface AnswerShown {
  call: string | null;
  summary: string | null;
  expect: unknown[];
  at: number | null;
  closed?: number;
}

/** The last answer typed from the page to what an agent asked, with what its harness made of it: its result for the call
 * (clipped; None: none yet) and whether that holds what was picked (None: not known yet).
 */
export interface AnswerNow {
  call: string | null;
  summary: string | null;
  expect: unknown[];
  at: number | null;
  closed?: number;
  result: string | null;
  recorded: boolean | null;
}

/** How a turn stopped short (knowledge's status.py `with_state`): interrupted (Esc), on an error it gave up on -- when,
 * its words, its HTTP status -- or cut off at a time alone.
 */
export interface StoppedNow {
  /** interrupted, error */
  kind: string;
  at: number | null;
  text?: string | null;
  /** the error's HTTP status, or its harness's word for it */
  status?: unknown;
}

/** Its model calls failing, retried (the reducer's `trouble`): since when, how often, the latest's error, whether it is
 * retried.
 */
export interface FailingNow {
  at: number;
  first: number;
  attempts: number;
  status: unknown;
  error: string | null;
  retrying: boolean;
}

/** A task its harness runs in the background (the reducer's), with its last sign of life. */
export interface TaskRunning {
  id: string;
  kind: string | null;
  label: string | null;
  started: number | null;
  output: string | null;
  event: number | null;
  event_at: number | null;
  written: number | null;
  active: number | null;
  /** whether the agent waits on it to go on with its work (True), or left it running once its work is done (False: a
   * server); None: its call did not say
   */
  waited_on: boolean | null;
}

/** The message its harness put back in its box, stopped (Esc) before any of its answer came: its words, when, and when
 * ag read the call before.
 */
export interface TakenBackNow {
  text: string;
  at: number;
  since: number | null;
}

/** How its harness's record says the turn stopped, where that ended it (the reducer's `stop`): how, when, its error and
 * HTTP status.
 */
export interface TurnStop {
  how: string;
  at: number | null;
  error: string | null;
  status: unknown;
}

/** The state's own words of what an agent's status came of (knowledge's status.py `with_state`): its StatusCode, how its
 * turn was cut off, when its newest call was hung up on, how its record says its turn stopped, and two facts of its
 * harness.
 */
export interface StateWords {
  code: StatusCode;
  /** "esc", "closed" */
  cut_off: string | null;
  cut: number | null;
  stop: TurnStop | null;
  /** its harness puts a message Esc stopped before any answer back in its box */
  takes_back: boolean;
  /** the messages its harness holds for its turn's end go with its process */
  queue_ends: boolean;
  /** the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader
   * of its events holds a status beside the events up to this row, never ahead of or behind them
   */
  as_of: number;
}

/** A dialog an agent's terminal shows that no hook reported (its driver's, as seen): its title, question, lines,
 * options, the one its cursor is on, whether it is a menu shown as it starts, since when, and the options its harness
 * ends after to update itself.
 */
export interface Shown {
  title?: string | null;
  question?: string | null;
  lines?: string[];
  options?: string[];
  cursor?: number | null;
  menu?: boolean;
  since?: number | null;
  restarts?: number[];
  panel?: boolean;
  details?: string[];
  field?: string | null;
  secret?: boolean;
}

/** A message sent from Chat, as the runtime keeps it until its harness has it: its send's id, words, when -- and, one
 * another agent sent or a watch's news, who it is from.
 */
export interface SentShown {
  cid: string | null;
  text: string;
  at: number;
  /** who it is from: another agent's message, or a watch's news (none: the user's) */
  sender?: Sender;
}

/** A message the runtime took and never gave its harness (DESIGN.md, "Step 41"): its terminal ended first, a key that
 * stops a turn took it back, its agent was stopped -- or the agent service stopped while it was being sent, and it may
 * not have reached the agent -- as Chat says it, so the person can send it again: its send's id, words, when, what came
 * of it -- and, one another agent sent or a watch's news, who it is from.
 */
export interface UnsentShown {
  cid: string | null;
  text: string;
  at: number;
  /** what came of it, a statement in the page's words: "not sent: <why>", or that the agent service stopped while it was
   * being sent and it may not have reached the agent
   */
  why: string;
  /** who it is from: another agent's message, or a watch's news (none: the user's) */
  sender?: Sender;
}

/** An agent started from the platform, as AgentAPI's `session` and `sessions` give it (knowledge's agents.py
 * `session_of`): its row under the table's names -- its role as AgentAPI says it, an app's attachment as its JSON --
 * and, where a runtime runs, what it holds of it now.
 */
export interface SessionRow {
  session_id: AgentId;
  /** its group now */
  gatherer: string;
  harness: string;
  cwd: string;
  permission_mode: string;
  /** ISO, UTC */
  created_at: string;
  turns: number;
  /** what the runtime last did with it: starting, running, idle, terminal, stopped, failed */
  status: string;
  last_error: string | null;
  /** when it was closed and kept to open again (0: not) */
  kept: number;
  model: string | null;
  started_as: string | null;
  /** when its process last ended (0: it runs, or never ran) */
  ended: number;
  /** the agent layer's own role of it: "coordinator", or none (an app's own agent is the platform's to record: its app
   * host's)
   */
  role: string | null;
  harness_id: string | null;
  /** (10.21, step 32.3c2) the client its runs run on; none: the home */
  machine: string | null;
  /** the runtime's: its messages waiting for its turn's end */
  queued?: string[];
  /** a terminal runs it */
  terminal?: boolean;
  answer?: AnswerShown | null;
  /** when anything was last typed into its terminal */
  typed?: number | null;
  /** when a key that stops a turn was typed there */
  stopped_at?: number | null;
  shown?: Shown | null;
  /** what its message box shows since that key: empty, holds */
  box?: string | null;
  fullscreen?: boolean;
  pid?: number | null;
  /** when its process started */
  since?: number | null;
  sent?: SentShown[];
  /** (11.13) on an instance whose data is a copy: why the server refused for good what this instance changed of the
   * session while it could not reach it (the session deleted there, its group changed there), which Chat says; absent
   * where nothing was refused
   */
  not_kept?: string;
}

/** An agent as the home lists it (knowledge's home.py: agents.py's `agents_of`, or the home's index, with the sessions
 * started here and every agent's status): its events and model calls and their sizes, its process, its name, harness
 * and last message; its session, if the platform started it; its status and what it came of. One started here with no
 * event yet is listed all the same, without what only its events say (`pid`, `alive`, `said_at`).
 */
export interface AgentRecord {
  channel: AgentId;
  /** its events of the conversation */
  events: number;
  /** its first event */
  created: number | null;
  last_event: number | null;
  /** its model calls */
  reads: number;
  last_read: number | null;
  cwd: string | null;
  tasks: number;
  est_tokens: number | null;
  real_tokens: number | null;
  limit_tokens: number | null;
  sent_tokens: number | null;
  /** the process of its newest call that named one, or that holds it open */
  pid?: number | null;
  alive?: boolean | null;
  /** when that process began having it */
  since?: number | null;
  holder?: Holder;
  harness: string | null;
  last_user_message: string | null;
  /** (step 30) who that message is from: its delivery's Sender -- another actor, a coordinator agent, a watch's news, an
   * app (by_user: its words the user's own) -- None: the user's own
   */
  last_user_by?: Sender | null;
  recap: Recap | null;
  name: Name | null;
  /** its latest activity */
  last: number | null;
  building: boolean;
  /** when its newest message was stored */
  said_at?: number | null;
  session?: SessionRow;
  /** its session's role, where it has one: a coordinator agent's */
  role?: string;
  /** the agent that started it, where one did (`actors_new`: its `started_by` record in its channel) */
  started_by?: AgentId;
  /** started as a subagent (`actors_new`'s `subagent`: its `started_by` record's), where it was: its replies are its
   * starter's to read, so the list never shows it finished unless the user touched it (DESIGN.md, "Step 26")
   */
  subagent?: boolean;
  answer?: AnswerNow;
  /** the page's word: running, background, asking, idle, error, closed */
  status: string;
  state: StateWords;
  turn_over: boolean;
  stopped: StoppedNow | null;
  failing: FailingNow | null;
  asking: AskView | null;
  background: TaskRunning[];
  /** (step 30) its own list of what it plans to do, as its task tools left it */
  todos?: TodoItem[];
  /** (step 30) when its list last changed */
  todos_at?: number | null;
  /** at work, or a build running for it */
  running: boolean;
  taken_back: TakenBackNow | null;
  /** the page may message it */
  chattable: boolean;
  /** its latest activity in its newest turn with a message of the user's own in it (the state's `user_turn_last`; null:
   * none ever was): what the list's Finished is measured by -- a turn another agent, a coordinator agent, a watch's
   * news or an app opened and the user said nothing in is not the user's to read
   */
  user_turn_last: number | null;
  /** (11.1, step 43 I3) the Lighthouse instance of the server it runs on, where another than the one asked: absent for
   * one of the instance asked, and always in a whole home
   */
  instance?: AgentInstance;
}

/** (11.1, step 43 I3) Where an agent of another Lighthouse instance of the server runs: only that instance holds and
 * drives it (agents.db's sessions.instance, the instances table).
 */
export interface AgentInstance {
  /** the instance's name */
  name: string;
  /** its folder */
  home: string;
  /** false: the server's router says it is not running (past its grace), and the agent is listed idle; true: it is;
   * null: not known
   */
  up: boolean | null;
}

/** A group and its agents, as the home lists it: newest created first; when it was made (its first event, else its
 * config's time), last active, last changed.
 */
export interface GroupRecord {
  name: string;
  policy: string | null;
  /** its database could not be read */
  error?: string;
  agents: AgentRecord[];
  last: number | null;
  /** an agent on its own: a group of one */
  alone?: boolean;
  /** when what it holds last changed */
  changed?: number;
  created: number | null;
}

/** A hook server ag started that still runs. */
export interface HookServer {
  port: number | null;
  pid: number | null;
  upstream: string | null;
}

/** A way to take a plan its harness proposed. */
export interface PlanChoice {
  id: string;
  label: string;
  title: string | null;
  primary: boolean;
}

/** How a reader asks for a change to the plan. */
export interface PlanChange {
  label: string;
  title: string | null;
}

/** How a reader answers what a harness asks: its words, the ways to take a plan. */
export interface AskSays {
  plan_verb: string;
  plan_choices: PlanChoice[];
  plan_change: PlanChange;
  own_answer: string;
}

/** A harness's words for a turn stopped short: the mark before them, an interruption, an error (with its HTTP status,
 * `{status}`, when known), and other reasons, by their names.
 */
export interface StoppedSays {
  lead: string;
  interrupted: string;
  error: string;
  error_status?: string;
  reasons?: Record<string, string>;
}

/** A block its model writes in a reply that its terminal draws apart (a proposed plan, say). */
export interface ReplyBlock {
  open: string;
  close: string;
  title: string;
}

/** What History can save where a harness reads it, of one kind: where, and whether the user may save it (true), else why
 * not.
 */
export interface SaveKind {
  where: string;
  /** true, or why the user saves it elsewhere */
  user: unknown;
}

/** What the page shows of a harness (its plugin's info): its label and mark, what it can do, how it words a stop or a
 * question, where it keeps memory, what History saves for it.
 */
export interface HarnessInfo {
  label: string;
  /** an SVG */
  mark: string | null;
  /** a session can be started on it from here */
  runs: boolean;
  /** harnesses that can take over this one's Lighthouse channel */
  switch_targets?: string[];
  fullscreen: boolean;
  stopped: StoppedSays;
  ask_says: AskSays;
  /** a terminal opened again asks again what it asked before */
  asks_shown_again: boolean;
  reply_block: ReplyBlock | null;
  /** a run of it can be given an MCP server's tools */
  mcp: boolean;
  memory_folder: string | null;
  saves: Record<string, SaveKind>;
}

/** Every group and its agents, at once (knowledge's home.py `home`): the hook servers ag started, what each harness is,
 * the harness taken for an agent that names none.
 */
export interface HomeRead {
  home: string;
  /** the home's one database */
  merged: boolean;
  now: number;
  running_seconds: number;
  gatherers: GroupRecord[];
  hook_servers: HookServer[];
  harness_info: Record<string, HarnessInfo>;
  harness_default: string;
}

/** A read's answer where it has none to give: the group has no database yet, or nothing is stored. */
export interface Failed {
  error: string;
}

/** An item of a context (knowledge's reads.py `context`), or one the next call will carry: an event, ag's made item, a
 * preamble's part -- its kind's group, its size and text (`clipped`: how much more there is).
 */
export interface Item {
  position: number | null;
  group: string;
  name: string;
  tokens: number;
  row_id: number | null;
  made_id: number | null;
  at: number | null;
  clipped: number;
  text: string;
}

/** A model call ag answered (a read) and its sizes. */
export interface ReadSizes {
  read_id: number;
  at: number | null;
  row_id: number | null;
  basis: unknown;
  recorded_tokens: number | null;
  est_tokens: number | null;
  real_tokens: number | null;
  limit_tokens: number | null;
  sent_tokens: number | null;
  preamble_tokens: number | null;
  /** the tasks begun by then */
  tasks: number;
  rebuild: boolean;
}

/** What the user wrote to the session as it worked, or sent between turns (the store's agent_records.py `typed`). */
export interface TypedText {
  text: string;
  at: number | null;
  sent: number | null;
  joins: boolean;
  chat?: boolean;
}

/** A task ag made of the agent's history. */
export interface AgentTask {
  index: number;
  name: string;
  description: string | null;
  first_row: number;
  last_row: number;
  tokens: number | null;
  started: number | null;
  ended: number | null;
}

/** A build of the agent's history (an analysis): why it started, how long it took, how it ended. */
export interface BuildRun {
  build_id: number;
  status: string;
  started: number | null;
  finished: number | null;
  through_row: number | null;
  error: string | null;
  reason: string | null;
}

/** A check of whether a message began a new task. */
export interface TaskCheck {
  row_id: number | null;
  asked: number | null;
  decided: number | null;
  new_task: boolean | null;
  why: string | null;
}

/** ag's own model calls for the agent, for one purpose. */
export interface LlmRow {
  purpose: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  seconds: number;
  errors: number;
  cost: number;
  unpriced: number;
  models: string[];
}

/** ag's own model calls for the agent, all told. */
export interface LlmTotal {
  calls: number;
  tokens_in: number;
  tokens_out: number;
  errors: number;
  cost: number;
  unpriced: number;
}

/** One of ag's own model calls for the agent. */
export interface LlmCall {
  purpose: string | null;
  started: number | null;
  seconds: number | null;
  tokens_in: number;
  tokens_out: number;
}

/** ag's own model calls for the agent, by what they were for. */
export interface Llm {
  by_purpose: LlmRow[];
  total: LlmTotal;
  calls: LlmCall[];
}

/** One kind of what all calls sent, added up. */
export interface UsageEntry {
  group: string;
  name: string;
  items: number;
  tokens: number;
}

/** Every item every call of the agent sent, added up by kind (knowledge's reads.py `_usage`). */
export interface Usage {
  tokens: number;
  entries: UsageEntry[];
  not_counted: number;
  calls: number;
  real_tokens: number;
  real_calls: number;
}

/** One agent over time (`detail`; knowledge's reads.py `agent`): its calls and their sizes, what is pending, what the
 * user typed, its tasks, builds and checks, ag's own model calls for it, what all its calls sent.
 */
export interface AgentDetail {
  gatherer: string;
  channel: AgentId;
  harness: string | null;
  reads: ReadSizes[];
  pending: Item[];
  typed: TypedText[];
  /** what the channel has since its latest call: the next call will carry it */
  after_read: Item[];
  tasks: AgentTask[];
  builds: BuildRun[];
  checks: TaskCheck[];
  rebuilds: number;
  llm: Llm;
  usage: Usage;
  llm_attributed_by_time: number;
}

/** The context a call sent (`read`; knowledge's reads.py `context`), in order; what the harness sent besides its
 * messages (`preamble`).
 */
export interface ReadItems {
  read_id: number;
  cut: unknown;
  at: number | null;
  basis: unknown;
  real_tokens: number | null;
  tokens: number;
  preamble: Item[];
  not_counted: number | null;
  items: Item[];
}

/** The items of one kind a read put in its context, and their size. */
export interface KindSize {
  name: string;
  tokens: number;
  items: number;
}

/** The items of one group of kinds a read put in its context, by kind. */
export interface GroupSize {
  group: string;
  tokens: number;
  items: number;
  by_name: KindSize[];
}

/** What a read put in its context, by kind (`read_by_kind`; knowledge's reads.py `read`). */
export interface ReadByKind {
  read_id: number;
  cut: unknown;
  at: number | null;
  real_tokens: number | null;
  groups: GroupSize[];
}

/** An event of an agent's own history (knowledge's reads.py `history`): its type (`name`), size, time and text
 * (`clipped`: how much more there is); after its newest, what is pending, as a context lists it.
 */
export interface HistoryItem {
  row_id: number | null;
  name: string;
  tokens: number;
  at: number | null;
  clipped: number;
  text: string;
  position?: number | null;
  group?: string;
  made_id?: number | null;
}

/** An agent's own events from a row (`agent_history`); `more` counts the rest. */
export interface AgentHistory {
  first_row: number;
  last_row: number | null;
  items: HistoryItem[];
  more: number;
}

/** A call a script makes (codex's code mode), as its harness's rules read it. */
export interface ToolCall {
  name: string | null;
  input: Json;
  action: unknown;
  view: Record<string, unknown>;
}

/** What its harness's rules read of a note: its kind, and the detail of it. */
export interface PartSaid {
  kind: string;
  detail: Record<string, unknown>;
}

/** The agent a result says a call spawned: its id, name, and whether it runs on after. */
export interface Spawned {
  id: string;
  name: string;
  later: boolean;
  /** an actor of the platform's, its id an agent's (a subagent `actors_new` started: knowledge/history/subagents.py),
   * not an agent inside its harness
   */
  actor?: boolean;
}

/** An actor an `actors_wait` result says is done, with its whole final reply: its id, and the reply. */
export interface Waited {
  id: AgentId;
  text: string;
}

/** What an agent made for the user to look at, as a part says it (knowledge/history/artifacts.py: each source a finder):
 * its kind, its key, its title, what was done to it, its version, and what showing it needs.
 */
export interface Artifact {
  /** what it is, which picks how a reader shows it: "page" (a page published with claude.ai's artifacts), "doc" (a
   * Claude Doc), "html" (a ```html page drawn live in the agent's reply); a reader shows a kind it has no way for by
   * its title
   */
  kind: string;
  /** its identity: one found again with the same key is the same artifact -- a later version of it, or it deleted */
  key: string;
  /** its name to show it by ("" where its source names none) */
  title: string;
  /** "made", "changed" or "deleted" */
  action: string;
  /** its version, where its source names one */
  version: string | null;
  /** what showing it needs: a page's or a doc's {url} (null: deleted, its link not named); an html block's {index}, its
   * place among its text's live blocks
   */
  show: Record<string, unknown>;
}

/** A part of an event, as its harness's rules read it, whatever harness wrote it (knowledge's parts.py `parts`), by
 * `kind`: "text" (`role`: user, assistant, system; an agent's, the type it gave it, `message_type`: persistent_message
 * or progress_update, its marker taken off `text`), "thinking" ("" when encrypted), "call" (`id`, `name`, `input`; what
 * it does and how it is shown, as its harness's rules read it: `action`, `view`; a script's `calls`), "result" (its
 * call's `id`, `error`, `text`; its harness's lines about the run taken off, `shown`, and what they said: `exit`,
 * `took`), "note" (`name`, `text`; what its harness's rules read of it: `said`) -- and what the agent layer's reading
 * of it says beside, where asked (`events`): a call's `label`, a shell command's `writes`, a result's `spawned` and, an
 * `actors_wait` result's, the actors done with their replies (`waited`), what an agent made for the user to look at
 * that a result or its reply's text says (`artifacts`), a skill's call that loaded it, a message another agent sent or
 * a watch's news who it is from (`sender`, on its first part of the user's words).
 */
export interface Part {
  kind: string;
  role?: string;
  text?: string;
  id?: string | null;
  name?: string | null;
  input?: Json;
  action?: unknown;
  view?: Record<string, unknown>;
  calls?: ToolCall[];
  error?: boolean;
  shown?: unknown;
  exit?: unknown;
  took?: unknown;
  said?: PartSaid;
  label?: string;
  /** a shell command's: the files it says it changes (lighthouse/utils/files' `says_writes`), read from no directory --
   * each as the command names it, a relative one from where it runs; none where it says none
   */
  writes?: string[];
  spawned?: Spawned;
  /** an `actors_wait` result's: each actor it says is done with a final reply, the reply whole (never cut to a preview)
   */
  waited?: Waited[];
  /** what an agent made for the user to look at that a result (by its call) or an agent's reply text says
   * (knowledge/history/artifacts.py's `found`): none where none
   */
  artifacts?: Artifact[];
  loaded_by?: string;
  sender?: Sender;
  message_type?: string | null;
}

/** One event in parts, as the transcript shows it (`event_parts`; knowledge's parts.py `event_parts`). */
export interface EventInParts {
  row_id: number;
  type: string;
  parts: Part[];
}

/** An event of the transcript: stored (its row), or pending (none). */
export interface TranscriptItem {
  row_id: number | null;
  type: string;
  at: number | null;
  parts: Part[];
}

/** An agent's transcript (`transcript`): its events, oldest first; whether it has earlier ones, and whether these reach
 * its newest.
 */
export interface Transcript {
  items: TranscriptItem[];
  earlier: boolean;
  newest: boolean;
}

/** An event as stored (`stored_events`): its row, agent, type, time as stored (ISO text), size, text and payload,
 * parsed.
 */
export interface StoredEvent {
  row_id: number;
  channel: string | null;
  type: string;
  at: string | null;
  tokens: number | null;
  text: string | null;
  payload: Json;
}

/** An event of a group, light (knowledge's group.py `events`): its row, agent, type, size, time and a preview of its
 * words.
 */
export interface GroupEvent {
  row_id: number;
  channel: string | null;
  type: string;
  tokens: number;
  at: number | null;
  text: string;
}

/** A group's events after a row (`group_events`), and whether more came past the limit. */
export interface GroupEvents {
  events: GroupEvent[];
  more: boolean;
}

/** An event whose words hold a query (knowledge's group.py `find`): its row, its words around the first match, and
 * whether they go on before and after.
 */
export interface FoundEvent {
  row_id: number;
  text: string;
  before: boolean;
  after: boolean;
}

/** The events whose words hold a query (`find`), and whether there were more. */
export interface Found {
  hits: FoundEvent[];
  more: boolean;
}

/** A task ag made of an agent's history (knowledge's tasks.py), from its first row. */
export interface GroupTask {
  channel: string;
  index: number;
  name: string;
  description: string | null;
  first_row: number;
  last_row: number;
  tokens: number | null;
}

/** How an agent's latest build of its own history stands, and the user messages since. */
export interface BuildState {
  since: number;
  build_id?: number | null;
  status?: string | null;
  started?: number | null;
  finished?: number | null;
  error?: string | null;
  reason?: string | null;
}

/** Each agent's tasks (`tasks`), oldest first, and its latest build. */
export interface GroupTasks {
  tasks: GroupTask[];
  builds: Record<string, BuildState>;
}

/** An event picked whole (knowledge's group.py `picked`), in parts. */
export interface PickedEvent {
  row_id: number;
  channel: string | null;
  type: string;
  tokens: number;
  at: number | null;
  parts: Part[];
}

/** An agent of the events picked: its working directory, and the rows of all its user messages. */
export interface PickedAgent {
  cwd: string | null;
  user_messages: number[];
}

/** The events a request picks, whole, in parts (`picked_events`), with their agents. */
export interface Picked {
  rows: [number, number][];
  events: PickedEvent[];
  agents: Record<string, PickedAgent>;
}

/** A group made (`make_group`): its name, and its title -- what the reader called it. */
export interface GroupNamed {
  group: string;
  title: string;
}

/** A move of agents between groups done (`move`): the agents moved, the app instances that went with them, those closed
 * for the other group's own one of their app ({id: its id}), from where, to where.
 */
export interface Moved {
  actors: AgentId[];
  apps: string[];
  joined: Record<string, string>;
  from: string;
  to: string;
}

/** A group's agents gone into another (`merge_groups`), some made a group of their own, or one on its own
 * (`split_group`): the group they are in now, the agents, the app instances that went with them, those closed for the
 * group's own one of their app (not for one on its own), and the group they left.
 */
export interface Regrouped {
  group: string;
  actors: AgentId[];
  apps: string[];
  joined?: Record<string, string>;
  from: string;
}

/** The other group's own instance of an app, which one moving is closed for. */
export interface AppJoins {
  id: string;
  title: string;
}

/** An app instance a move or merge would take along: its id, app and title; and the other group's own one it would be
 * closed for.
 */
export interface AppPlanned {
  id: string;
  app: string;
  title: string;
  joins?: AppJoins;
}

/** What `move` would do, nothing done (`move_plan`): the agents, from where, to where, each group's agents before and
 * after, the app instances it takes.
 */
export interface MovePlan {
  actors: AgentId[];
  from: string;
  to: string;
  before: Record<string, number>;
  after: Record<string, number>;
  apps: AppPlanned[];
}

/** What `merge_groups` would do, nothing done (`merge_plan`): from where, to where, how many agents move, each group's
 * agents before, the app instances it takes.
 */
export interface MergePlan {
  from: string;
  to: string;
  actors: number;
  before: Record<string, number>;
  apps: AppPlanned[];
}

/** The model ag's policies call, as config.toml says it. */
export interface LlmSettings {
  model: string;
  api_base: string;
  key_env: string;
}

/** The policies there are, and the one a new group gets. */
export interface PoliciesSettings {
  default: string;
  available: string[];
}

/** The pollers there are, and those a new group gets. */
export interface PollersSettings {
  default: string[];
  available: string[];
}

/** ag's [cli]: the group it runs in, the harness a new agent starts on, and each harness's entry (its plain values). */
export interface CliSettings {
  gatherer: string;
  /** (10.3) [start] harness as written: the harness a new agent starts on where it names none ("": none set, Claude Code
   * where it runs)
   */
  harness: string;
  harnesses: Record<string, Record<string, unknown>>;
}

/** config.toml as the page shows it (`config`, and what `set_defaults` and `save_config` leave): its path, text and
 * `version`, and what it says -- `error`, why it does not parse; `exists` false before ag first ran here; the model
 * variables set in the agent layer's environment.
 */
export interface Config {
  path: string;
  exists: boolean;
  text: string;
  version: string;
  error: string;
  env: Record<string, string>;
  llm: LlmSettings;
  policies: PoliciesSettings;
  pollers: PollersSettings;
  cli: CliSettings;
}

/** A model a harness lists: its id, name and words. */
export interface ModelListed {
  slug: string;
  name: string;
  description: string;
}

/** A harness's models, as it lists them (`models`), and the one it takes by default. */
export interface Models {
  models: ModelListed[];
  default: string | null;
}

/** What a new agent can start with here (`start_options`): the permission modes, whether it can run in a terminal, the
 * harnesses it can run on, and the one it starts on by default.
 */
export interface StartOptions {
  harness_info?: Record<string, HarnessInfo>;
  harness_default?: string;
  permission_modes: string[];
  terminals: boolean;
  harnesses: string[];
  /** (10.3) the harness a new agent starts on where it names none: [start] harness where it runs here, else Claude Code
   * where it runs, else the first that runs; "": none runs
   */
  start_harness: string;
  /** whether this home keeps every group in one log and supports agents on their own */
  merged?: boolean;
  /** (10.22, step 35) the group what starts at the list's top gets, and a terminal's agent where it names none: [start]
   * group as written, "default" where none is set; "." one group per terminal session
   */
  start_group?: string;
}

/** what the group's policy says came of what it was asked (a build of an agent's history): a JSON object of the policy's
 * own, as it gives it
 */
export type PolicyAnswer = Record<string, unknown>;

/** A `complete` job (`job`; the model's Job): what it was given, and once it is over, its answer. */
export interface JobNow {
  id: string;
  group: string;
  purpose: string;
  agent: string | null;
  prompt_tokens: number;
  running: boolean;
  model: string;
  output: string;
  /** why there is none ("stopped": its process stopped) */
  error: string;
  finished: number | null;
}

/** A file a save writes: its path, what is done (create, append, replace), the text it gets. */
export interface SaveFile {
  path: string;
  action: string;
  text: string;
}

/** What `save_for_harness` does, or would: planned (no `version`) -- its files, where, what may keep it from being read,
 * the harness's folder, its harness and the plan's version -- or, written, the files saved and where.
 */
export interface Saving {
  files?: SaveFile[];
  saved?: string[];
  where: string;
  note?: string;
  home?: string | null;
  harness?: string;
  version?: string;
}

/** An agent that changed a file lately (`writers`; lighthouse/utils/files/who.py's): its group, id, when, how (created,
 * modified, deleted) -- its latest change of the file.
 */
export interface Writer {
  gatherer: string;
  channel: AgentId;
  at: number;
  how: string;
}

/** The app an agent is the own agent of, as `lighthouse actors` names it. */
export interface AppShown {
  name: string;
  label: string;
}

/** An agent as `lighthouse actors` shows it (coordination's reach.py `shown`): its id, name, status, harness, directory,
 * what it was asked, its recap, when last active, whether it is the asker, a coordinator agent, the agent that started
 * it and, one started so, whether the user touched it; where its group's saved ones are read, whether it is saved and
 * its folder (the platform's to fill); an app's own agent's app (and, its older form, `<app>: true`); the group it is
 * in; and as some answers add: a change of a file's (`who`), what it said and was asked in its latest turn (`show`),
 * its row's id and group (`reach`, `find`); the link to it (`link`).
 */
export interface ActorShown {
  saved?: boolean;
  folder?: unknown;
  id: AgentId;
  channel: AgentId;
  /** the link to it, `ag://agents/<id>` (`ag://actors/<id>` before the rename, still opened), which an agent writes in a
   * reply -- `[its name](ag://agents/<id>)` -- for the user to open its Chat with a click
   */
  link?: string;
  name?: string | null;
  status?: string;
  harness?: string | null;
  cwd?: string | null;
  asked?: string | null;
  recap?: string | null;
  last?: number | null;
  you?: boolean;
  gatherer_agent?: boolean;
  /** the agent that started it, where one did (`actors_new`) */
  started_by?: AgentId;
  /** (10.20) for an actor another agent started (`started_by`): whether the user has interacted with it -- messaged,
   * answered, renamed, saved or moved it (the application's `touched`) -- which leaves it the user's to close: the
   * agent service never closes it once it has answered, and its starter leaves it open. Left out where the application
   * did not answer
   */
  touched?: boolean;
  app?: AppShown;
  over?: unknown;
  group?: string | null;
  other?: boolean;
  how?: string;
  at?: number;
  said?: string | null;
  turns?: unknown;
  now?: unknown;
  changed?: unknown[];
  started_as?: string | null;
  coordinator?: boolean;
  shown?: Json;
  [key: string]: unknown;
}

/** An app that starts an agent of its own (`lighthouse actors apps`). */
export interface AppStarter {
  name: string;
  label: string;
  about: string | null;
}

/** How a message sent was taken: the agent's runtime status, whether a terminal runs it, and (10.36) where it waits to
 * be given its harness, what for.
 */
export interface SentTo {
  status: string;
  terminal: boolean;
  /** (10.36) taken, not given yet: what it waits for -- its harness to start (its terminal's first message, or one held
   * behind it), or its agent's turn to end. None: given at once
   */
  waits?: string;
}

/** The agents' part of a page that stands alone (`snapshot`; knowledge's home.py `snapshot`): the home, every agent over
 * time, and its last read's contents -- by kind, and item by item -- each by its group and id (or read's id) joined by
 * a NUL.
 */
export interface Snapshot {
  home: HomeRead;
  agents: Record<string, AgentDetail | Failed>;
  reads: Record<string, ReadByKind | Failed>;
  contexts: Record<string, ReadItems | Failed>;
}

/** An event of the app host's records, or an app's own (`app_events`): Event's fields, its time as the log stored it
 * (ISO text) -- what the app host hands its apps -- and nothing read of it (no parts nor cuts).
 */
export interface AppEvent {
  row: number;
  type: string;
  /** when it was stored, as the log keeps it: ISO text */
  at: string | null;
  agent: AgentId | null;
  text: string | null;
  payload: Json;
  /** kept beside it by ag: its channel, an app's own, ... */
  properties: Record<string, Json>;
  /** a conversation's event as its harness's rules read it (knowledge's parts.py `parts`): each {kind: text, thinking,
   * call, result or note, ...}; none for a record, or where not read (`app_events`)
   */
  parts: Part[];
  /** where `events` cut its bodies to a preview: fetched whole by `event_body` */
  cut: Cut[];
}

/** What the agent service says of itself as a connection attaches (`attach`). */
export interface Attached {
  /** how far its `rings` have gone */
  version: Version;
  /** under the supervisor: it ends with the platform there */
  supervised: boolean;
  /** when it started (epoch seconds) */
  started: number;
  home: string;
  pid: number;
}

/** Who a message an agent was given is from, where another agent sent it, a watch's news told it, an app sent its own
 * message or a prompt the agent scheduled for itself fired (lighthouse/agents/model/sender.py): `from` "actor",
 * "coordinator", "update" (a watch's news), "app" or "schedule" (a prompt it scheduled, which its harness sends as the
 * user's: Claude Code's ScheduleWakeup, CronCreate, a /loop's); the sender's `id` (a coordinator agent's None where it
 * named none; news: the actor watched; an app's: its name; a schedule's: its task's), an actor's `name`, a coordinator
 * agent's `over` (its scope's label), news' `how` and `watch`, an app's `kind` (which of the messages its manifest
 * declares it is), `fields` (that message's data) and `by_user` (whether its words are the user's own, which the app
 * carries: else the app's own), the message's own words (`text`). As the runtime recorded it as it delivered the
 * message -- a scheduled prompt, as the harness's own record says it fired; one delivered before step 22.4b, as its
 * envelope says.
 */
export interface Sender {
  from: string;
  id: string | null;
  name: string | null;
  over?: string | null;
  how?: string;
  watch?: number;
  kind?: string | null;
  fields?: Record<string, Json>;
  by_user?: boolean;
  /** (11.3) an app's, as its manifest declares the kind (apps protocol 1.16): what the group's other agents are shown of
   * it -- "line" (a request the user made in the app: its `line`, and the user's own `words` it carries whole), "none"
   * (the app's own work: nothing); none: as before
   */
  shared?: string;
  /** (11.3) an app's, as its manifest declares the kind: "line" -- once the turn it started is over, its agent's own
   * history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of its words;
   * none: whole
   */
  kept?: string;
  /** (11.3) the line `shared` and `kept` show: the app's label and its kind's line, filled from its fields */
  line?: string;
  text: string;
}

/** What an app's own message is (`send`'s `said`): which of the messages its manifest declares (`[[messages]]`'s `kind`;
 * None: none it names) and that message's data (`fields`), which Chat fills the kind's line with as plain text.
 * `by_user`: its words are the user's own, which the app carries (a Notes line the user sends); else (none) the app's
 * own.
 */
export interface Said {
  kind?: string | null;
  fields?: Record<string, Json>;
  by_user?: boolean;
  /** (11.3) an app's, as its manifest declares the kind (apps protocol 1.16): what the group's other agents are shown of
   * it -- "line" (a request the user made in the app: its `line`, and the user's own `words` it carries whole), "none"
   * (the app's own work: nothing); none: as before
   */
  shared?: string;
  /** (11.3) an app's, as its manifest declares the kind: "line" -- once the turn it started is over, its agent's own
   * history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of its words;
   * none: whole
   */
  kept?: string;
  /** (11.3) the line `shared` and `kept` show: the app's label and its kind's line, filled from its fields */
  line?: string;
}

/** `lighthouse actors list`: the asker's group (`gatherer`), its id (`you`), the node a coordinator agent is over
 * (`node`), the actors (each with whether it is saved and its folder), the coordinator agents over it (`over`, the
 * nearest first), how many closed ones are not listed.
 */
export interface ActorsListed {
  gatherer: string;
  you: unknown;
  node: string | null;
  actors: ActorShown[];
  over: ActorShown[];
  closed: number;
}

/** `lighthouse actors coordinators`: the asker's id, its node, the coordinator agents over it (the nearest first) and, a
 * coordinator agent's, those under it.
 */
export interface CoordinatorsShown {
  you: unknown;
  node: string | null;
  over: ActorShown[];
  under: ActorShown[];
}

/** `lighthouse actors who`: the file's path, and the actors that changed it lately, the latest first (one of another
 * group by its id and group alone: `other`).
 */
export interface WhoChanged {
  path: string;
  actors: ActorShown[];
}

/** `lighthouse actors send`: sent, to whom, and how its session took it. */
export interface ActorMessaged {
  sent: boolean;
  to: ActorShown;
  session: SentTo;
}

/** `lighthouse actors new`: started, the actor (with whether it is saved and its folder, where it was put in one), the
 * asker's words as a lead (a subagent's start that made it one), an app's agent's app ({name, label, key, root}; and
 * its older form, `<app>:` {key, root}).
 */
export interface ActorStarted {
  started: boolean;
  actor: ActorShown;
  /** a subagent's start that made the asker the coordinator agent of its folder (`place`'s `lead`): what that means for
   * the asker, in words it is told
   */
  lead?: string;
  app?: Record<string, unknown>;
  [key: string]: unknown;
}

/** `lighthouse actors apps`: the apps that start an agent of their own. */
export interface AppsOffered {
  apps: AppStarter[];
}

/** An actor waited on (`actors_wait`): its id, name, status, whether it is done, and, done, its whole final reply (none:
 * not done, or it said nothing).
 */
export interface ActorWaited {
  id: AgentId;
  name: string | null;
  status: string;
  done: boolean;
  reply: string | null;
}

/** `lighthouse actors wait`: each actor waited on, in the order named. */
export interface ActorsWaited {
  actors: ActorWaited[];
  /** (10.31) why it ended before its time with an actor not done: its agent service stopping gracefully (the wait ended
   * where each one is, its answer still given) -- the caller's to ask again
   */
  cut?: string;
}

/** `lighthouse actors close`: whether the actor was closed now, or is to be once its turn is over (`pending`: the
 * asker's own), and the actor.
 */
export interface ActorClosed {
  closed: boolean;
  pending: boolean;
  actor: ActorShown;
}

/** Whom an agent reaches (organization's reach.py), for the application's own answers to it (the list's folders): its
 * group (`gatherer`), its id, whether it is a coordinator agent and its scope's label, the agents it reaches (it first;
 * each with `started_as`, `group`, `coordinator`, `status`, `last`), and the coordinator agents over it (ids, the
 * nearest first).
 */
export interface Reach {
  gatherer: string;
  you: string;
  coordinator: boolean;
  label: string | null;
  agents: ActorShown[];
  over: string[];
}

/** A turn's start, as Chat's view starts its turns (`events`' `openings`; lighthouse/agents/knowledge/history/drawn.py):
 * the row of the message that starts it, when it was stored, its words (whole: what Chat draws of a turn it holds by
 * its message alone, and matches the sends with -- step 36's (B)), their kind (the harness's rules': "user", a command
 * typed...), and -- one not none's (the session's first, another's; an app's carrying the user's words) -- who it is
 * from.
 */
export interface Opening {
  row: number;
  at: number | null;
  text: string;
  kind: string;
  sender: Json | null;
}

/** (10.31) `watch_look`: each watch looked at, in the order given. */
export interface WatchesLooked {
  looked: WatchLooked[];
}

/** (10.31) One watch looked at (`watch_look`). */
export interface WatchLooked {
  id: number;
  group: string;
  seen_running: boolean;
  /** its target over: the status its watcher is told of */
  tell?: string | null;
  /** the watch ended by a move: what its watcher is told */
  moved?: string | null;
  /** the group its watcher is told in (moved) */
  told_in?: string | null;
}

/** (10.31) `watch_tell`: told, or why not. */
export interface WatchTold {
  told: boolean;
  /** not told: its watcher's box cannot take it now -- told at a later look */
  busy?: string | null;
  /** not told, and not tried again */
  failed?: string | null;
}

/** (10.31) `subagents_look`: each subagent looked at. */
export interface SubagentsLooked {
  looked: SubagentLooked[];
}

/** (10.31) One subagent looked at (`subagents_look`). */
export interface SubagentLooked {
  id: AgentId;
  group: string;
  answered: boolean;
}

/** (10.31) `watches_handover`. */
export interface WatchesHandedOver {
  watches: Json[];
  next: number;
}

/** (10.31) `watches_handed`. */
export interface WatchesHanded {
  handed: number[];
}

/** (10.34) `subagents_handover`. */
export interface SubagentsHandedOver {
  subagents: Json[];
}

/** (11.4, step 43 I5b) A Lighthouse instance of the server, as the agent service knows it (the instances table) and the
 * router says it is up.
 */
export interface LighthouseInstance {
  /** its id (its home's id.json) */
  id: string;
  /** its name */
  name: string;
  /** its folder, on its machine */
  home: string;
  /** the machine it runs on (its host name) */
  machine: string;
  /** true: joined to the router (or gone less than its grace); false: not running; null: not known (a whole home, or the
   * router not answering)
   */
  up: boolean | null;
}

/** (11.4, step 43 I5b) The Lighthouse instances of this home's server: which this one is, which is the first (the one
 * whose apps and agents were there before instances were kept), and each.
 */
export interface LighthouseInstances {
  /** this instance's id (null: not registered yet) */
  own: string | null;
  /** the first instance's id */
  first: string | null;
  /** whether this home is an instance of a server (step 42's split): false for a whole home, its server's only instance
   */
  split: boolean;
  /** every instance, the first first */
  instances: LighthouseInstance[];
}

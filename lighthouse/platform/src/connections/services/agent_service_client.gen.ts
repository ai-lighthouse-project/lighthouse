// agent_api 11.14's client and types: GENERATED from lighthouse/agents/protocols/agent_api.json by
// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is
// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).

import { type CallOptions, type ClientOptions, RpcClient, type RpcFeed } from "../../../../utils/rpc/client.ts";

export const INTERFACE = "agent_api";
export const VERSION = "11.14";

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
	/** the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader of
	 * its events holds a status beside the events up to this row, never ahead of or behind them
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
	/** (11.10) the executor is on the machine the agent's run is on, so its harness's own tools would act on the same files
	 * and processes (`[agents] machine_tools = "native"` keeps them then)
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
	/** (10.3) its harness has a machine part (DESIGN.md, step 23: Claude Code, Codex): its commands and edits can run in an
	 * executor, which the platform opens for it as it starts (step 25)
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
	 * terminal did not start again, or ended as it started (no run of it is live: its next message or terminal starts one,
	 * with a token, or says why it can't); starting: its terminal started again with a token, not ready yet; asking:
	 * started again with a token, at a menu or a dialog its harness shows as it starts (waiting on the user in its
	 * terminal: `why` says what it shows), or not ready long after it started; stored (32.3c0): launched between 32.2b and
	 * 32.3b1, its harness sending no token to the relay's executor routes (its registration holds it), started again once
	 * its turn is over, as a waiting one is (not answered as said: it has a token)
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
	 * model read them, `details` a line about each, `field` the label of words it asks for (`secret`: not shown as typed);
	 * neither options nor field: asked, but too much for a panel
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
	/** the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader of
	 * its events holds a status beside the events up to this row, never ahead of or behind them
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
	 * none ever was): what the list's Finished is measured by -- a turn another agent, a coordinator agent, a watch's news
	 * or an app opened and the user said nothing in is not the user's to read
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
	/** false: the server's router says it is not running (past its grace), and the agent is listed idle; true: it is; null:
	 * not known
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
	/** an actor of the platform's, its id an agent's (a subagent `actors_new` started: knowledge/history/subagents.py), not
	 * an agent inside its harness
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
	/** what it is, which picks how a reader shows it: "page" (a page published with claude.ai's artifacts), "doc" (a Claude
	 * Doc), "html" (a ```html page drawn live in the agent's reply); a reader shows a kind it has no way for by its title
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
	 * answered, renamed, saved or moved it (the application's `touched`) -- which leaves it the user's to close: the agent
	 * service never closes it once it has answered, and its starter leaves it open. Left out where the application did not
	 * answer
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
	 * history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of its words; none:
	 * whole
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
	 * history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of its words; none:
	 * whole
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

/** start's arguments. */
export interface StartArgs {
	spec: StartSpec;
}

/** send's arguments. */
export interface SendArgs {
	agent: AgentId;
	text: string;
	sender?: string | null;
	said?: Said | null;
	note?: string | null;
	cid?: string | null;
	group?: string | null;
	cols?: number;
	rows?: number;
	fullscreen?: boolean | null;
}

/** switch_harness's arguments. */
export interface SwitchHarnessArgs {
	agent: AgentId;
	harness: string;
}

/** stop's arguments. */
export interface StopArgs {
	agent: AgentId;
}

/** answer's arguments. */
export interface AnswerArgs {
	agent: AgentId;
	ask_id: string;
	choice: Record<string, unknown>;
}

/** dismiss_notice's arguments. */
export interface DismissNoticeArgs {
	agent: AgentId;
	group: string;
	notice: Record<string, unknown>;
}

/** close's arguments. */
export interface CloseArgs {
	agent: AgentId;
}

/** reopen's arguments. */
export interface ReopenArgs {
	agent: AgentId;
}

/** discard's arguments. */
export interface DiscardArgs {
	agent: AgentId;
}

/** rename's arguments. */
export interface RenameArgs {
	agent: AgentId;
	name: string;
	group?: string | null;
	harness?: string | null;
	cwd?: string | null;
}

/** actors_list's arguments. */
export interface ActorsListArgs {
	all?: boolean;
	actor?: AgentId | null;
}

/** actors_coordinators's arguments. */
export interface ActorsCoordinatorsArgs {
	actor?: AgentId | null;
}

/** actors_show's arguments. */
export interface ActorsShowArgs {
	ref: string;
	actor?: AgentId | null;
}

/** actors_who's arguments. */
export interface ActorsWhoArgs {
	path: string;
	actor?: AgentId | null;
}

/** actors_send's arguments. */
export interface ActorsSendArgs {
	ref: string;
	text: string;
	with_actors?: string[];
	actor?: AgentId | null;
}

/** actors_new's arguments. */
export interface ActorsNewArgs {
	text: string;
	cwd?: string | null;
	harness?: string | null;
	model?: string | null;
	like?: string | null;
	name?: string | null;
	place?: string | null;
	group?: string | null;
	app?: string | null;
	subagent?: boolean;
	stay?: boolean;
	actor?: AgentId | null;
}

/** actors_apps's arguments. */
export interface ActorsAppsArgs {
	actor?: AgentId | null;
}

/** actors_wait's arguments. */
export interface ActorsWaitArgs {
	refs: string[];
	seconds?: number;
	actor?: AgentId | null;
}

/** actors_close's arguments. */
export interface ActorsCloseArgs {
	ref?: string | null;
	actor?: AgentId | null;
}

/** actors_reach's arguments. */
export interface ActorsReachArgs {
	actor?: AgentId | null;
}

/** actors_find's arguments. */
export interface ActorsFindArgs {
	ref: string;
	ownable?: boolean;
	shown?: boolean;
	actor?: AgentId | null;
}

/** agents's arguments. */
export interface AgentsArgs {
	group?: string | null;
	closed?: boolean;
	page?: number | null;
}

/** state's arguments. */
export interface StateArgs {
	agent: AgentId;
}

/** agent_now's arguments. */
export interface AgentNowArgs {
	agent: AgentId;
	group: string;
}

/** detail's arguments. */
export interface DetailArgs {
	agent: AgentId;
	group: string;
}

/** harnesses's arguments. */
export interface HarnessesArgs {
}

/** models's arguments. */
export interface ModelsArgs {
	harness: string;
}

/** open_terminal's arguments. */
export interface OpenTerminalArgs {
	agent: AgentId;
	cols: number;
	rows: number;
	fullscreen?: boolean;
	group?: string | null;
}

/** type's arguments. */
export interface TypeArgs {
	terminal: string;
	data: string;
}

/** resize's arguments. */
export interface ResizeArgs {
	terminal: string;
	cols: number;
	rows: number;
}

/** output's arguments. */
export interface OutputArgs {
	terminal: string;
}

/** make_group's arguments. */
export interface MakeGroupArgs {
	name: string;
	as_title?: boolean;
}

/** rename_group's arguments. */
export interface RenameGroupArgs {
	name: string;
	to: string;
}

/** merge_groups's arguments. */
export interface MergeGroupsArgs {
	source: string;
	into: string;
}

/** split_group's arguments. */
export interface SplitGroupArgs {
	group: string;
	agents: AgentId[];
	into: string | null;
	settings?: boolean;
}

/** move's arguments. */
export interface MoveArgs {
	agents: AgentId[];
	group: string;
	source?: string | null;
}

/** set_scope's arguments. */
export interface SetScopeArgs {
	coordinator: AgentId;
	scope: Scope;
}

/** set_role's arguments. */
export interface SetRoleArgs {
	agent: AgentId;
	role: string | null;
}

/** scopes's arguments. */
export interface ScopesArgs {
}

/** covering's arguments. */
export interface CoveringArgs {
	agent: AgentId;
}

/** events's arguments. */
export interface EventsArgs {
	agent: AgentId;
	group: string;
	after?: number;
	before?: number | null;
	types?: string[] | null;
	skip?: string[] | null;
	limit?: number;
	preview?: number | null;
	stored?: boolean;
	reads_after?: number | null;
	newest?: Record<string, number> | null;
	spans?: boolean;
	uncut?: string[] | null;
	tail?: number | null;
	openings?: boolean;
	digests?: boolean;
	scoped?: boolean;
}

/** event_body's arguments. */
export interface EventBodyArgs {
	agent: AgentId;
	row: number;
	path: unknown[];
	group: string;
}

/** turn_files's arguments. */
export interface TurnFilesArgs {
	agent: AgentId;
	group: string;
	start: number;
	next?: number | null;
	floor?: number;
	late?: number | null;
	cwd?: string;
	left_out?: number[] | null;
	part?: string;
	first?: number;
	last?: number | null;
	index?: number | null;
}

/** turn_file's arguments. */
export interface TurnFileArgs {
	agent: AgentId;
	group: string;
	start: number;
	next?: number | null;
	floor?: number;
	late?: number | null;
	cwd?: string;
	left_out?: number[] | null;
	path: string;
}

/** turn_counts's arguments. */
export interface TurnCountsArgs {
	agent: AgentId;
	group: string;
	starts: number[];
	end?: number | null;
	left_out?: number[] | null;
}

/** event's arguments. */
export interface EventArgs {
	row: number;
}

/** transcript's arguments. */
export interface TranscriptArgs {
	agent: AgentId;
	group: string;
	after?: number | null;
	before?: number | null;
}

/** read's arguments. */
export interface ReadArgs {
	read_id: number;
	group: string;
}

/** group_events's arguments. */
export interface GroupEventsArgs {
	group: string;
	agent?: AgentId | null;
	after?: number;
	limit?: number;
	preview?: number;
}

/** tasks's arguments. */
export interface TasksArgs {
	group: string;
	agent?: AgentId | null;
}

/** find's arguments. */
export interface FindArgs {
	group: string;
	query: string;
	agent?: AgentId | null;
	around?: number;
	limit?: number;
}

/** picked_events's arguments. */
export interface PickedEventsArgs {
	group: string;
	rows: unknown[];
}

/** image's arguments. */
export interface ImageArgs {
	row: number;
	call_id: string;
	group: string;
}

/** build's arguments. */
export interface BuildArgs {
	agent: AgentId;
	group: string;
}

/** complete's arguments. */
export interface CompleteArgs {
	group: string;
	prompt: string;
	instruction: string;
	purpose?: string;
	agent?: AgentId | null;
}

/** save_for_harness's arguments. */
export interface SaveForHarnessArgs {
	kind: string;
	made: Record<string, unknown>;
	target: string;
	directory?: string;
	harness?: HarnessName;
	version?: string;
}

/** app_events's arguments. */
export interface AppEventsArgs {
	group: string;
	types: string[];
	after?: number;
	agent?: AgentId | null;
	agents?: AgentId[] | null;
	properties?: Record<string, string> | null;
	limit?: number | null;
}

/** config's arguments. */
export interface ConfigArgs {
}

/** set_model's arguments. */
export interface SetModelArgs {
	model: string;
	api_base?: string | null;
	key_env?: string | null;
}

/** set_defaults's arguments. */
export interface SetDefaultsArgs {
	version: string;
	policy?: string | null;
	pollers?: string[] | null;
	gatherer?: string | null;
	harness?: string | null;
}

/** save_config's arguments. */
export interface SaveConfigArgs {
	text: string;
	version: string;
}

/** whoami's arguments. */
export interface WhoamiArgs {
	token: string;
}

/** contribute's arguments. */
export interface ContributeArgs {
	contributions: Contributions;
}

/** changes's arguments. */
export interface ChangesArgs {
	since?: Version | null;
}

/** new_events's arguments. */
export interface NewEventsArgs {
	after: number;
	group?: string | null;
}

/** home_records's arguments. */
export interface HomeRecordsArgs {
	group: string;
	agents: AgentId[];
}

/** put_away's arguments. */
export interface PutAwayArgs {
	agent: AgentId;
	unused_since: number;
}

/** session's arguments. */
export interface SessionArgs {
	agent: AgentId;
}

/** run_of's arguments. */
export interface RunOfArgs {
	actor: AgentId;
	token?: string | null;
}

/** old_rule's arguments. */
export interface OldRuleArgs {
}

/** sessions's arguments. */
export interface SessionsArgs {
}

/** output_after's arguments. */
export interface OutputAfterArgs {
	terminal: string;
	since: number;
	wait?: number;
}

/** merge_plan's arguments. */
export interface MergePlanArgs {
	source: string;
	into: string;
}

/** move_plan's arguments. */
export interface MovePlanArgs {
	agents: AgentId[];
	group: string;
	source?: string | null;
}

/** agent_history's arguments. */
export interface AgentHistoryArgs {
	agent: string;
	first_row: number;
	last_row?: number | null;
	group: string;
}

/** event_parts's arguments. */
export interface EventPartsArgs {
	row: number;
	group: string;
}

/** job's arguments. */
export interface JobArgs {
	job_id: string;
	wait?: number;
}

/** read_by_kind's arguments. */
export interface ReadByKindArgs {
	read_id: number;
	group: string;
}

/** stop_job's arguments. */
export interface StopJobArgs {
	job_id: string;
}

/** stored_events's arguments. */
export interface StoredEventsArgs {
	group: string;
	rows: unknown[];
}

/** group_names's arguments. */
export interface GroupNamesArgs {
}

/** has_calls's arguments. */
export interface HasCallsArgs {
	agent: AgentId;
	group: string;
}

/** runs_under's arguments. */
export interface RunsUnderArgs {
	group: string;
}

/** writers's arguments. */
export interface WritersArgs {
	directories: string[];
	since: number;
}

/** home_agents's arguments. */
export interface HomeAgentsArgs {
}

/** listening's arguments. */
export interface ListeningArgs {
}

/** live_replies's arguments. */
export interface LiveRepliesArgs {
	agent: string;
	group: string;
}

/** rings's arguments. */
export interface RingsArgs {
	since?: Version | null;
}

/** serve_at's arguments. */
export interface ServeAtArgs {
	url: string;
}

/** shutdown's arguments. */
export interface ShutdownArgs {
}

/** snapshot's arguments. */
export interface SnapshotArgs {
}

/** start_options's arguments. */
export interface StartOptionsArgs {
}

/** start_watching's arguments. */
export interface StartWatchingArgs {
}

/** attach's arguments. */
export interface AttachArgs {
}

/** leave's arguments. */
export interface LeaveArgs {
}

/** version's arguments. */
export interface VersionArgs {
}

/** listed's arguments. */
export interface ListedArgs {
	url: string;
	at: number;
}

/** watch_look's arguments. */
export interface WatchLookArgs {
	watches: Json[];
	now?: number | null;
}

/** watch_tell's arguments. */
export interface WatchTellArgs {
	watch: Json;
	tell?: string | null;
	moved?: string | null;
	told_in?: string | null;
}

/** subagents_look's arguments. */
export interface SubagentsLookArgs {
	subagents: Record<string, string>;
	now?: number | null;
}

/** watches_handover's arguments. */
export interface WatchesHandoverArgs {
}

/** watches_handed's arguments. */
export interface WatchesHandedArgs {
	ids: number[];
}

/** subagents_handover's arguments. */
export interface SubagentsHandoverArgs {
}

/** lighthouse_instances's arguments. */
export interface LighthouseInstancesArgs {
}

/** route's arguments. */
export interface RouteArgs {
	to: string;
	op: string;
	args?: unknown;
	wait?: number;
}

/** agent_api's ops, typed, over client.ts's RpcClient: `AgentApiClient.connect(path)`, connected on its first call. A
 * call resolves with its answer, or rejects with an RpcError of the kind it is answered with.
 */
export class AgentApiClient {
	readonly rpc: RpcClient;

	constructor(rpc: RpcClient) {
		this.rpc = rpc;
	}

	static connect(path: string, options: ClientOptions = {}): AgentApiClient {
		return new AgentApiClient(new RpcClient(path, { ...options, interface: INTERFACE, version: VERSION }));
	}

	/** A new agent, started as `spec` says (a coordinator: role "coordinator", in `group` or on its own run under it; whom
	 * it coordinates its scope, `set_scope`).
	 */
	start(args: StartArgs, options: CallOptions = {}): Promise<Started> {
		return this.rpc.call("start", args, options) as Promise<Started>;
	}

	/** A message to the agent: now if its turn is over, else queued for when it is. `sender`: another agent's id or an
	 * app's name, which the agent is told. `said`: an app's own message, what it is (not the user's words it carries):
	 * kept with it as who it is from (a Sender of `from` "app"), which Chat draws it by; None: the message is the user's,
	 * typed as theirs. `note` (10.12): the app's message not typed and never waking the agent, but kept in its channel as
	 * a note its next model call carries -- a context_stream in the stream so named (the app's label) -- once per `cid`;
	 * needs `sender` and `said`. `cid`: the message's id, as the caller knows it. `group`: the group of an agent not
	 * started here, taken in to be messaged. A terminal the message opens: `cols` x `rows`, `fullscreen` as
	 * `open_terminal` takes it (None: as its harness runs best).
	 */
	send(args: SendArgs, options: CallOptions = {}): Promise<Sent> {
		return this.rpc.call("send", args, options) as Promise<Sent>;
	}

	/** Change the harness on an existing Lighthouse channel at the next model-call boundary or when the current turn ends.
	 */
	switch_harness(args: SwitchHarnessArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("switch_harness", args, options) as Promise<Version>;
	}

	/** Its turn stopped (Esc); an idle agent's process ended. */
	stop(args: StopArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("stop", args, options) as Promise<Version>;
	}

	/** What it asks (its `asking`, the one whose id is `ask_id`) answered with `choice`: a question's answers, a plan taken
	 * or not, a permission given or not, a menu's option picked.
	 */
	answer(args: AnswerArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("answer", args, options) as Promise<Version>;
	}

	/** Dismiss the specific model error or question shown in Chat. A question blocking its turn is cancelled in the
	 * harness.
	 */
	dismiss_notice(args: DismissNoticeArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("dismiss_notice", args, options) as Promise<Version>;
	}

	/** Closed: its process ended, and none wanted until it is opened again (`reopen`); kept in the list's Closed. */
	close(args: CloseArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("close", args, options) as Promise<Version>;
	}

	/** A closed agent open again: its process started anew on its conversation. */
	reopen(args: ReopenArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("reopen", args, options) as Promise<Version>;
	}

	/** An agent that never started, forgotten. */
	discard(args: DiscardArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("discard", args, options) as Promise<Version>;
	}

	/** Its name, here and inside its harness: what came of it there. */
	rename(args: RenameArgs, options: CallOptions = {}): Promise<Renamed> {
		return this.rpc.call("rename", args, options) as Promise<Renamed>;
	}

	/** `lighthouse actors [list]`: the actors of the asker's group -- a coordinator agent's, those its scope covers -- not
	 * closed (`all`: every one), each one's id, name, status, harness, directory, what it was last asked and its recap,
	 * whether it is saved and its folder (the application's: its `saved` and `marks`), and an app's own agent's app; and
	 * the coordinator agents over it, the nearest first. Asked as its caller: an agent, itself (an `actor` refused); the
	 * platform, the agent `actor` names (service/callers.py).
	 */
	actors_list(args: ActorsListArgs = {}, options: CallOptions = {}): Promise<ActorsListed> {
		return this.rpc.call("actors_list", args, options) as Promise<ActorsListed>;
	}

	/** `lighthouse actors coordinators`: the coordinator agents over the asker, the nearest first -- and, a coordinator
	 * agent's, those under it. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor`
	 * names (service/callers.py).
	 */
	actors_coordinators(args: ActorsCoordinatorsArgs = {}, options: CallOptions = {}): Promise<CoordinatorsShown> {
		return this.rpc.call("actors_coordinators", args, options) as Promise<CoordinatorsShown>;
	}

	/** `lighthouse actors show <ref>`: one actor the asker reaches (`ref`: its id or the start of it, its name, or
	 * `coordinator`), with what it was asked and said last in its latest turn, what it is doing, and the files its latest
	 * turn changed. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names
	 * (service/callers.py).
	 */
	actors_show(args: ActorsShowArgs, options: CallOptions = {}): Promise<ActorShown> {
		return this.rpc.call("actors_show", args, options) as Promise<ActorShown>;
	}

	/** `lighthouse actors who <path>`: the actors that changed the file in the last day, the latest first -- those the
	 * asker reaches in full, any other by its id and group alone. Asked as its caller: an agent, itself (an `actor`
	 * refused); the platform, the agent `actor` names (service/callers.py).
	 */
	actors_who(args: ActorsWhoArgs, options: CallOptions = {}): Promise<WhoChanged> {
		return this.rpc.call("actors_who", args, options) as Promise<WhoChanged>;
	}

	/** `lighthouse actors send <ref> <text>`: the message to the actor `ref` names (`coordinator`: the coordinator agent of
	 * the smallest scope over the asker and the actors `with_actors` names, of any group), in an envelope saying who it is
	 * from and how to answer -- typed into its terminal, or one opened for it, who it is from kept beside it (the
	 * runtime's `delivered` record); and kept in the asker's channel (`actor_message`). Asked as its caller: an agent,
	 * itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py).
	 */
	actors_send(args: ActorsSendArgs, options: CallOptions = {}): Promise<ActorMessaged> {
		return this.rpc.call("actors_send", args, options) as Promise<ActorMessaged>;
	}

	/** `lighthouse actors new <text>`: a new actor in the asker's group -- a coordinator agent's above groups: in `group`,
	 * or the group `place` names -- started with the message: in `cwd`, on `harness` and `model`, as given, else as the
	 * actor `like` names has them, else as the asker's; named `name`; put where `place` says in the platform's list
	 * (`--folder`'s path: made if new; a folder's coordinator agent's, from its folder, its own by default) -- where it
	 * goes is the application's to say (its `place`, `placed`). `app`: the agent of a new instance of that app (one that
	 * starts an agent of its own: `actors_apps`). `subagent`: a subagent of the asker's, for an independent part of its
	 * task -- where it goes, and whether the asker is made the coordinator agent of its folder (a lead), the application's
	 * to say (`place`, told `subagent`); made one, the answer's `lead` tells it what that means (DESIGN.md, "Step 26"). A
	 * subagent is closed by the agent service once it has answered a turn its starter opened -- not while at work, nor
	 * after a turn the user opened -- unless `stay`; a follow-up from its starter opens it again (both kept in its
	 * `started_by` record). Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor`
	 * names (service/callers.py).
	 */
	actors_new(args: ActorsNewArgs, options: CallOptions = {}): Promise<ActorStarted> {
		return this.rpc.call("actors_new", args, options) as Promise<ActorStarted>;
	}

	/** `lighthouse actors apps`: the apps that start an agent of their own (`actors_new`'s `app`), each its name, label and
	 * what it is. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names
	 * (service/callers.py).
	 */
	actors_apps(args: ActorsAppsArgs = {}, options: CallOptions = {}): Promise<AppsOffered> {
		return this.rpc.call("actors_apps", args, options) as Promise<AppsOffered>;
	}

	/** `lighthouse actors wait <ref>...`: once every actor `refs` names is done, or `seconds` on: each one's id, name,
	 * status, whether it is done, and, done, its whole final reply (what its latest turn said last, not clipped as a
	 * watch's news is). Done as a watch decides it (`actors_when`): not at work -- idle, closed, or stopped on an error;
	 * not while it waits on the user or on work it left running in the background -- after it was seen at work (at a look
	 * of the wait, or busy since the newest message delivered to it), or once a message on its way to it had time to start
	 * it; one with no message on its way is done at once if it is not at work. Run on a thread of its own, behind no other
	 * call (not ordered), and ended early, each one where it is, once its request is (its client gone, or it cancelled).
	 * Refused for an actor the asker does not reach, as `actors_send`, and for the asker itself. Asked as its caller: an
	 * agent, itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py).
	 */
	actors_wait(args: ActorsWaitArgs, options: CallOptions = {}): Promise<ActorsWaited> {
		return this.rpc.call("actors_wait", args, options) as Promise<ActorsWaited>;
	}

	/** `lighthouse actors close [ref]`: an actor closed. No `ref` (or the asker's own): the asker itself, once its turn is
	 * over -- its reply stored, its watchers told first: a close the agent service's look at the watches carries out, not
	 * at work as a watch has it -- or at once where it is not at work now (`pending` says which). A `ref`: an actor the
	 * asker reaches and started (`started_by`), or, the asker a coordinator agent, one its scope covers -- closed now, as
	 * the platform closes one (`stop`: its process ended, kept to open again). Refused for any other, and for one this
	 * agent service does not run. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent
	 * `actor` names (service/callers.py).
	 */
	actors_close(args: ActorsCloseArgs = {}, options: CallOptions = {}): Promise<ActorClosed> {
		return this.rpc.call("actors_close", args, options) as Promise<ActorClosed>;
	}

	/** Whom the agent reaches, as the application's own answers to its `lighthouse actors` read it (the list's folders: the
	 * platform's). Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names
	 * (service/callers.py).
	 */
	actors_reach(args: ActorsReachArgs = {}, options: CallOptions = {}): Promise<Reach> {
		return this.rpc.call("actors_reach", args, options) as Promise<Reach>;
	}

	/** The agent `ref` names for the asker, as `actors_reach` lists one (`coordinator`: the nearest coordinator agent over
	 * it); `ownable`: never a coordinator agent, as saving and filing refuse one; (10.35) `shown`: with `shown`, it as
	 * `lighthouse actors when` and `watches` show it, an app's own agent named by its app. Asked as its caller: an agent,
	 * itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py).
	 */
	actors_find(args: ActorsFindArgs, options: CallOptions = {}): Promise<ActorShown> {
		return this.rpc.call("actors_find", args, options) as Promise<ActorShown>;
	}

	/** The agents, as a list shows them: `group`'s (None: every group's), the closed ones with `closed`, a page of them at
	 * a time (`page`).
	 */
	agents(args: AgentsArgs = {}, options: CallOptions = {}): Promise<AgentSummary[]> {
		return this.rpc.call("agents", args, options) as Promise<AgentSummary[]>;
	}

	/** What the agent is doing now (`state`'s reducer over the log), at the version it was at: its AgentNow, of its state
	 * alone -- no read of the home, so what is seen of its process and the runtime's row are not in it (`agent_now` has
	 * them). NotFound: no such agent.
	 */
	state(args: StateArgs, options: CallOptions = {}): Promise<AgentNow> {
		return this.rpc.call("state", args, options) as Promise<AgentNow>;
	}

	/** What is the agent's now and not an event (`AgentNow`): its record as the home lists it, read for it alone
	 * (knowledge's home.py `actors`) -- the status the Sidebar shows -- and the runtime's queue and terminal. NotFound:
	 * the home lists no such agent of the group.
	 */
	agent_now(args: AgentNowArgs, options: CallOptions = {}): Promise<AgentNow> {
		return this.rpc.call("agent_now", args, options) as Promise<AgentNow>;
	}

	/** Its model calls and the context each was given. `group`: as the history calls' -- the group the caller names the
	 * agent under, whose log holds it.
	 */
	detail(args: DetailArgs, options: CallOptions = {}): Promise<AgentDetail | Failed> {
		return this.rpc.call("detail", args, options) as Promise<AgentDetail | Failed>;
	}

	/** The harnesses an agent can run on here, and what is known of each: the default first. */
	harnesses(args: HarnessesArgs = {}, options: CallOptions = {}): Promise<Harness[]> {
		return this.rpc.call("harnesses", args, options) as Promise<Harness[]>;
	}

	/** The models a new agent of the harness can run on: {models: [{slug, name, description}], default}. */
	models(args: ModelsArgs, options: CallOptions = {}): Promise<Models> {
		return this.rpc.call("models", args, options) as Promise<Models>;
	}

	/** The agent's own terminal, started if it has none: its id, for `type`, `resize` and `output`. `group`: as `send`'s,
	 * the group of an agent not started here, taken in to be opened.
	 */
	open_terminal(args: OpenTerminalArgs, options: CallOptions = {}): Promise<string> {
		return this.rpc.call("open_terminal", args, options) as Promise<string>;
	}

	/** What was typed, as typed (sessions.py's `type`: a key that stops a turn held while the platform's own keys go in).
	 * `data` is UTF-8, the page's keys as it sends them.
	 */
	type(args: TypeArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("type", args, options) as Promise<null>;
	}

	/** Its process told its new size (sessions.py's `resize`). */
	resize(args: ResizeArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("resize", args, options) as Promise<null>;
	}

	/** What the terminal prints, from what it shows now. */
	output(args: OutputArgs, options: CallOptions = {}): Promise<RpcFeed<string>> {
		return this.rpc.feed("output", args, options) as Promise<RpcFeed<string>>;
	}

	/** A new group -> {group: its name, title}. `as_title`: `name` is what the reader calls it, the group named after it as
	 * ag takes a name.
	 */
	make_group(args: MakeGroupArgs, options: CallOptions = {}): Promise<GroupNamed> {
		return this.rpc.call("make_group", args, options) as Promise<GroupNamed>;
	}

	/** The group called `to` from now on. */
	rename_group(args: RenameGroupArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("rename_group", args, options) as Promise<Version>;
	}

	/** Every agent of the group `source` moved into `into`, its log joined to the other's, everything of it going too ->
	 * what moved.
	 */
	merge_groups(args: MergeGroupsArgs, options: CallOptions = {}): Promise<Regrouped> {
		return this.rpc.call("merge_groups", args, options) as Promise<Regrouped>;
	}

	/** The agents of `group` made a group of their own, named after `into` (as `make_group`'s `as_title`), the rest of
	 * their tasks with them -- `settings`: given `group`'s settings -- or, `into` None, one agent on its own -> what
	 * moved.
	 */
	split_group(args: SplitGroupArgs, options: CallOptions = {}): Promise<Regrouped> {
		return this.rpc.call("split_group", args, options) as Promise<Regrouped>;
	}

	/** The agents of the group `source` moved to `group`, each with the rest of its task -> what moved. */
	move(args: MoveArgs, options: CallOptions = {}): Promise<Moved> {
		return this.rpc.call("move", args, options) as Promise<Moved>;
	}

	/** Whom the coordinator agent coordinates from now on: `scope`, whole (a repeat changes nothing). NotFound for no
	 * coordinator agent of that id.
	 */
	set_scope(args: SetScopeArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("set_scope", args, options) as Promise<Version>;
	}

	/** The running agent `agent` made a coordinator agent (`role` "coordinator") or an ordinary one again (null), from now
	 * on -- besides `start`, where a role is given as an agent starts. Its stored role and its role record follow: made
	 * one, the record says `lead`, and its scope is the platform's to set (`set_scope`): till then it covers no one;
	 * ordinary again, its scope is dropped and its record says it is one no longer ({role: null}). Nothing at launch
	 * changes: no restart, and an agent made a coordinator agent so is told nothing of its role at launch -- not
	 * coordinator.md, which is for the coordinator agents the user starts (DESIGN.md, "Step 26": a lead, told what to do
	 * as it is made one). A repeat changes nothing. Invalid for another role; NotFound for no agent of that id started
	 * here.
	 */
	set_role(args: SetRoleArgs, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("set_role", args, options) as Promise<Version>;
	}

	/** Every coordinator agent's scope (an empty one where none is set). */
	scopes(args: ScopesArgs = {}, options: CallOptions = {}): Promise<Record<string, Scope>> {
		return this.rpc.call("scopes", args, options) as Promise<Record<string, Scope>>;
	}

	/** The coordinator agents whose scopes cover the agent, the nearest first (the smallest; of two equal, the older
	 * coordinator agent's) -- a coordinator agent's, those whose scopes include its own.
	 */
	covering(args: CoveringArgs, options: CallOptions = {}): Promise<Covering[]> {
		return this.rpc.call("covering", args, options) as Promise<Covering[]>;
	}

	/** A page of the agent's events (`EventPage`; lighthouse/agents/knowledge/history/events.py): after row `after` (its
	 * cursor) and before row `before` (None: to the newest), of `types` alone (None: any) and none of `skip`, `limit` at
	 * most. Each event as it was stored, a conversation's as its harness's rules read it (`parts`; its text and payload
	 * too with `stored`), every body longer than `preview` characters cut to it (None: none), but the user's and the
	 * model's words and its thinking. With them the agent's events withdrawn now, and its model calls after read
	 * `reads_after` (-1: from the one before the page's first row; None: none). A message another agent sent, or a watch's
	 * news: who it is from, as its first part of the user's words' `sender` (a Sender). `newest` ({type: n}): of each type
	 * it names, the newest n alone, up to the page's bound -- that type's rows before them left out of the page, its
	 * cursor as it was (a reader that takes a type's newest n reads the same rows as from them all: Chat's backend's
	 * records, step 36). `spans`: each text sent once -- in an event, a string of 64 characters or more found in its
	 * longest string sent empty, the page's `spans` saying where it was and where in the longest it is (in UTF-16 code
	 * units), for its reader to put back. `uncut`: of these types, no body cut (records a reader reads whole). `group`: as
	 * the history calls'. `tail` (n): the latest turn -- the one before `before` -- as Chat draws it (EventPage's
	 * `outline`; step 36's "Chat reads what it shows"): its start, its n newest conversation events and what of the rest
	 * it draws, whole; the rest outlined. `openings`: each turn's start beside the page (EventPage's `openings`).
	 * `digests`: of its records, each whose message is stored with its words' digest as matched (the agent's own messages
	 * to other actors before the latest turn too) -- a first read's (step 36's B2). `scoped`: require the actor to belong
	 * to the named group in the same log snapshot, or raise NotFound.
	 */
	events(args: EventsArgs, options: CallOptions = {}): Promise<EventPage> {
		return this.rpc.call("events", args, options) as Promise<EventPage>;
	}

	/** One body of the agent's event of row `row`, whole: the value at `path` in it (a Cut's), as `events` has it with
	 * nothing cut. NotFound: no such event of the agent, or nothing there.
	 */
	event_body(args: EventBodyArgs, options: CallOptions = {}): Promise<Json> {
		return this.rpc.call("event_body", args, options) as Promise<Json>;
	}

	/** A turn's files and commands as Chat's files panel shows them (lighthouse/agents/knowledge/history/turn_files.py):
	 * every file the turn's calls touched, as each call says (call_files.py: its words and result, the executor's records
	 * of its file tools; step 39), without its lines (each source's `blocks` left out, `created` said), and every call it
	 * made -- {files, commands}. The turn: its message's row `start`, the next turn's `next` (None: the latest turn), the
	 * turn before's `floor` (notes stored ahead of its message are read back to it), `late` the row its calls' late
	 * results are looked for up to (None: the newest), `left_out` the rows the context leaves out (events the harness took
	 * back: none read but the agent's own); paths read from the session's directory `cwd`. `group`: as the history calls'.
	 * `part`: "all" (the default) -- that, and `count`, how many commands; "head" -- what Chat draws first: {commands,
	 * count}, the latest 2 commands by their lines and each one before them by its kind alone ({have: "kind", shape,
	 * loaded, program}); "lines" -- {commands, first, count}, the commands `first` to `last` (None: the end) each by its
	 * line alone ({have: "line", text, error, running, changed, exit, took, loaded, call: {name, view: {shape,
	 * description}}, program}); "one" -- {command, index, count}, the command `index` whole (null: none); "files" --
	 * {files, count}. A lighthouse_exec program's commands -- its lighthouse.say calls among them, each in its place --
	 * each say which program they are of: `program` {id, n, of, text, error} (its call's id, or one a Codex script ran its
	 * run's; its place there; how many calls it made; its row's line, the description it was given; whether it failed),
	 * its first whole also `code` and `output` (what it printed; null where not known). The turn read once for them, kept
	 * until the database has a newer row.
	 */
	turn_files(args: TurnFilesArgs, options: CallOptions = {}): Promise<Json> {
		return this.rpc.call("turn_files", args, options) as Promise<Json>;
	}

	/** One file of a turn's files (`turn_files`), its sources each with its lines (`blocks`), cut as the turn's files are:
	 * {path, sources} -- sources null where the turn touched no such file.
	 */
	turn_file(args: TurnFileArgs, options: CallOptions = {}): Promise<Json> {
		return this.rpc.call("turn_file", args, options) as Promise<Json>;
	}

	/** What each of a run of turns did, for Chat to show of a turn it holds by its message alone (a first read's earlier
	 * turns: step 36's step 2): the turns from each row of `starts` to the next, the last to `end` (None: the newest) --
	 * {counts: [{row, calls, replied}]}, `calls` how many commands its calls made as Chat counts them (a program's or a
	 * script's each one, a skill loaded one, a to-do list none), `replied` whether the agent said or thought anything in
	 * it; `left_out` the rows the context leaves out.
	 */
	turn_counts(args: TurnCountsArgs, options: CallOptions = {}): Promise<Json> {
		return this.rpc.call("turn_counts", args, options) as Promise<Json>;
	}

	/** One event of ag's log, by its row. NotFound: none. */
	event(args: EventArgs, options: CallOptions = {}): Promise<Event> {
		return this.rpc.call("event", args, options) as Promise<Event>;
	}

	/** data.transcript: its conversation, after row `after` or before row `before`. */
	transcript(args: TranscriptArgs, options: CallOptions = {}): Promise<Transcript | Failed> {
		return this.rpc.call("transcript", args, options) as Promise<Transcript | Failed>;
	}

	/** What one model call was given: each item, in order. */
	read(args: ReadArgs, options: CallOptions = {}): Promise<ReadItems | Failed> {
		return this.rpc.call("read", args, options) as Promise<ReadItems | Failed>;
	}

	/** A group's events after row `after` (the agent's alone, with one), light, oldest first, `limit` at most (the view's
	 * group.events): {events: [{row_id, channel, type, tokens, at, text}], more (there are others after)}, each one's
	 * `text` the first `preview` characters of its words, its spaces made one -- a user message's as ag cleaned it, its
	 * harness's wrapper taken off; a tool call's line. {error}: no database, or nothing stored yet.
	 */
	group_events(args: GroupEventsArgs, options: CallOptions = {}): Promise<GroupEvents | Failed> {
		return this.rpc.call("group_events", args, options) as Promise<GroupEvents | Failed>;
	}

	/** What ag's context made of a group's history (the agent's alone, with one; the view's tasks.tasks): {tasks:
	 * [{channel, index, name, description, first_row, last_row, tokens}], builds: {agent: {since, build_id, status,
	 * reason, started, finished, error}}} -- each agent's tasks, and its latest build of its own with how many user
	 * messages it has after the last row that went through.
	 */
	tasks(args: TasksArgs, options: CallOptions = {}): Promise<GroupTasks | Failed> {
		return this.rpc.call("tasks", args, options) as Promise<GroupTasks | Failed>;
	}

	/** The group's events (the agent's alone, with one) whose words hold the query, any case, oldest first, `limit` at most
	 * (the view's group.find): {hits: [{row_id, text, before, after}], more (there are others)}, `text` the words around
	 * the first match, `around` characters either side (its stored JSON's, where only that holds it), `before` and `after`
	 * whether its words go on past it. {error}: no database.
	 */
	find(args: FindArgs, options: CallOptions = {}): Promise<Found | Failed> {
		return this.rpc.call("find", args, options) as Promise<Found | Failed>;
	}

	/** The events of picked rows (each a row, or a [first, last] run of them) that are the group's agents', whole, oldest
	 * first, each in parts as `event_parts` reads one (the view's group.picked): {rows (the rows picked, as runs), events:
	 * [{row_id, channel, type, tokens, at, parts}], agents: {agent: {cwd (its newest model call's), user_messages (the
	 * rows of all its user messages)}}}. Refused: none picked, more than one request may pick, none of the group's.
	 */
	picked_events(args: PickedEventsArgs, options: CallOptions = {}): Promise<Picked | Failed> {
		return this.rpc.call("picked_events", args, options) as Promise<Picked | Failed>;
	}

	/** The image a call's result holds: its media type and its bytes. NotFound: none. */
	image(args: ImageArgs, options: CallOptions = {}): Promise<[string, string]> {
		return this.rpc.call("image", args, options) as Promise<[string, string]>;
	}

	/** The agent's group's policy asked to build its history now: what the policy says came of it (ag's {started},
	 * {running}, {few}, {failed}; {} for a policy that does not build). The build is in the log.
	 */
	build(args: BuildArgs, options: CallOptions = {}): Promise<PolicyAnswer> {
		return this.rpc.call("build", args, options) as Promise<PolicyAnswer>;
	}

	/** The group's model asked, in the background, for what the instruction (its system message) says of `prompt`, logged
	 * as `purpose` and put to `agent` too where one is named: a job's id, its result in `changes`.
	 */
	complete(args: CompleteArgs, options: CallOptions = {}): Promise<string> {
		return this.rpc.call("complete", args, options) as Promise<string>;
	}

	/** What the group's model made of picked history -- an AGENTS.md ("agents"), memories ("memory"), a skill ("skill"):
	 * `made` {output, memories, name} -- saved where `harness` reads it (the default one, Claude Code, where the caller
	 * names none), its paths and formats the harness's: `target` "dir" (the sessions of `directory`) or "user" (every one
	 * of this user's). Without `version`, the plan: {files: [{path, action, text}], where, note, home, harness, version};
	 * with the plan's `version`, written -> {saved: [paths], where}. Refused: what can't be saved there, or a file changed
	 * since the plan.
	 */
	save_for_harness(args: SaveForHarnessArgs, options: CallOptions = {}): Promise<Saving> {
		return this.rpc.call("save_for_harness", args, options) as Promise<Saving>;
	}

	/** The group's events of `types` after row `after`, oldest first, `limit` at most: in `agent`'s channel, in one of
	 * `agents`', and with `properties` beside them (an app's instance's: {app, instance}), as many as are given.
	 */
	app_events(args: AppEventsArgs, options: CallOptions = {}): Promise<AppEvent[]> {
		return this.rpc.call("app_events", args, options) as Promise<AppEvent[]>;
	}

	/** ag's settings (its config.toml): the model its policies call, its policies, its pollers. */
	config(args: ConfigArgs = {}, options: CallOptions = {}): Promise<Config> {
		return this.rpc.call("config", args, options) as Promise<Config>;
	}

	/** The model ag's policies call, run on `api_base` with the key in the environment variable `key_env` (None: as they
	 * are; "": none): what ag says it now runs on.
	 */
	set_model(args: SetModelArgs, options: CallOptions = {}): Promise<ModelSet> {
		return this.rpc.call("set_model", args, options) as Promise<ModelSet>;
	}

	/** What a new group gets -- its policy, its pollers -- the group ag files a harness it starts into when none is named,
	 * and the harness a new agent starts on (`harness`, one of the harnesses Lighthouse has; "": none set), each given set
	 * in ag's settings as they were read (`version`, as `config` answers it): ag's settings now. Invalid: one ag does not
	 * take. Refused: no settings yet, or they changed since they were read.
	 */
	set_defaults(args: SetDefaultsArgs, options: CallOptions = {}): Promise<Config> {
		return this.rpc.call("set_defaults", args, options) as Promise<Config>;
	}

	/** ag's settings, its config.toml, replaced by `text`, as the reader edited the one they read (`version`): as `config`
	 * answers them. Invalid: it does not parse. Refused: it changed since it was read.
	 */
	save_config(args: SaveConfigArgs, options: CallOptions = {}): Promise<Config> {
		return this.rpc.call("save_config", args, options) as Promise<Config>;
	}

	/** The agent a token was given to (NotFound: none). */
	whoami(args: WhoamiArgs, options: CallOptions = {}): Promise<AgentId> {
		return this.rpc.call("whoami", args, options) as Promise<AgentId>;
	}

	/** What every agent started from now on is given. */
	contribute(args: ContributeArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("contribute", args, options) as Promise<null>;
	}

	/** The agents whose state changed after version `since`, each as it is now (its AgentNow, as `state` answers it),
	 * oldest change first (one discarded as a deletion); `since` None: every agent listed, a snapshot. A list for now; a
	 * feed, every change then each as it comes, once the application follows it (DESIGN.md's plan).
	 */
	changes(args: ChangesArgs = {}, options: CallOptions = {}): Promise<Change[]> {
		return this.rpc.call("changes", args, options) as Promise<Change[]>;
	}

	/** Each event of ag's log after row `after` (of `group`, None: every group's), then each as it is written: a feed. */
	new_events(args: NewEventsArgs, options: CallOptions = {}): Promise<RpcFeed<Event>> {
		return this.rpc.feed("new_events", args, options) as Promise<RpcFeed<Event>>;
	}

	/** The records of those agents of the group, each with its session, as the home lists them (knowledge's home.py
	 * `actors`): read for them alone.
	 */
	home_records(args: HomeRecordsArgs, options: CallOptions = {}): Promise<AgentRecord[]> {
		return this.rpc.call("home_records", args, options) as Promise<AgentRecord[]>;
	}

	/** The platform's own process for the agent ended as the platform's own end ends it, kept -- shown Idle, and resumed by
	 * its next message or terminal -- if nothing was done with it since `unused_since` (sessions.py's `put_away`): whether
	 * it was.
	 */
	put_away(args: PutAwayArgs, options: CallOptions = {}): Promise<boolean> {
		return this.rpc.call("put_away", args, options) as Promise<boolean>;
	}

	/** The agent's session, as `sessions` lists it. */
	session(args: SessionArgs, options: CallOptions = {}): Promise<SessionRow> {
		return this.rpc.call("session", args, options) as Promise<SessionRow>;
	}

	/** As whom a call the platform carries for an agent is answered -- its MCP server's (/mcp/<actor>), `lighthouse apps`'
	 * and agapps' (/api/apps/agent, /api/apps/agent/call), its edit guard's (/api/apps/guard): the rule an agent's hello
	 * is held to (service/callers.py). `actor`: the agent the call is made as; `token`: the run token it carries (none: it
	 * carries none). Refused: a token that is no agent run's, or another agent's run's than `actor`'s; none where
	 * `actor`'s run was given one. The platform keeps an answer a while (shared/run_tokens.ts).
	 */
	run_of(args: RunOfArgs, options: CallOptions = {}): Promise<RunOf> {
		return this.rpc.call("run_of", args, options) as Promise<RunOf>;
	}

	/** (10.19, step 32.3a) The runs still on the old rule -- answered as they say with no run token -- and those that could
	 * not be started again with one: each with its state and why (OldRuleRun). Listed once, as the agent service first
	 * started on 10.19's code: the runs live then with no token. A waiting one is started again with a token once its turn
	 * is over, its conversation kept; a kept one (started outside the agent service) until it ends. Empty once every run
	 * has a token.
	 */
	old_rule(args: OldRuleArgs = {}, options: CallOptions = {}): Promise<OldRuleRun[]> {
		return this.rpc.call("old_rule", args, options) as Promise<OldRuleRun[]>;
	}

	/** Every session started from the platform, newest first, as its table has it (sessions.py's `list`). */
	sessions(args: SessionsArgs = {}, options: CallOptions = {}): Promise<SessionRow[]> {
		return this.rpc.call("sessions", args, options) as Promise<SessionRow[]>;
	}

	/** What the terminal printed after byte `since`, waiting up to `wait` seconds for something (sessions.py's `output`):
	 * (those bytes, where they end, whether they start further back than asked -- all that is kept --, its exit code or
	 * None). None: it has no terminal. A reading that starts over has a full screen drawn all again by its process
	 * (sessions.py's `redraw`), as what is kept may not hold all of it.
	 */
	output_after(args: OutputAfterArgs, options: CallOptions = {}): Promise<[string, number, boolean, number | null] | null> {
		return this.rpc.call("output_after", args, options) as Promise<[string, number, boolean, number | null] | null>;
	}

	/** What `merge_groups` would do, nothing done, for the page to ask first (groups.py's `merge_plan`): {from, to, actors,
	 * before, apps}.
	 */
	merge_plan(args: MergePlanArgs, options: CallOptions = {}): Promise<MergePlan> {
		return this.rpc.call("merge_plan", args, options) as Promise<MergePlan>;
	}

	/** What `move` would do, nothing done, for the page to ask first (groups.py's `plan`): {actors, from, to, before,
	 * after, apps}.
	 */
	move_plan(args: MovePlanArgs, options: CallOptions = {}): Promise<MovePlan> {
		return this.rpc.call("move_plan", args, options) as Promise<MovePlan>;
	}

	/** data.history: the agent's own events from row `first_row` (to `last_row`), each clipped; to its newest, what its
	 * model answered that no call has stored yet.
	 */
	agent_history(args: AgentHistoryArgs, options: CallOptions = {}): Promise<AgentHistory | Failed> {
		return this.rpc.call("agent_history", args, options) as Promise<AgentHistory | Failed>;
	}

	/** One event as the transcript shows it, in parts (the view's parts.event_parts). */
	event_parts(args: EventPartsArgs, options: CallOptions = {}): Promise<EventInParts | Failed> {
		return this.rpc.call("event_parts", args, options) as Promise<EventInParts | Failed>;
	}

	/** A `complete` job as it is once it is over, or `wait` seconds have passed (0: now): {id, group, purpose, agent,
	 * prompt_tokens, running, model, output, error, finished}. NotFound: no such job, or one over long ago.
	 */
	job(args: JobArgs, options: CallOptions = {}): Promise<JobNow> {
		return this.rpc.call("job", args, options) as Promise<JobNow>;
	}

	/** data.read: what the read put in the context, by kind -- each group's and each name's tokens and items. */
	read_by_kind(args: ReadByKindArgs, options: CallOptions = {}): Promise<ReadByKind | Failed> {
		return this.rpc.call("read_by_kind", args, options) as Promise<ReadByKind | Failed>;
	}

	/** A `complete` job's process stopped, if it runs: its answer says so ("stopped"). */
	stop_job(args: StopJobArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("stop_job", args, options) as Promise<null>;
	}

	/** The events `rows` as stored, each payload parsed (the view's group.stored). */
	stored_events(args: StoredEventsArgs, options: CallOptions = {}): Promise<StoredEvent[]> {
		return this.rpc.call("stored_events", args, options) as Promise<StoredEvent[]>;
	}

	/** The home's groups, by name (the store's groups.py `group_names`): each with a log or a config of its own, but those
	 * merged into another.
	 */
	group_names(args: GroupNamesArgs = {}, options: CallOptions = {}): Promise<string[]> {
		return this.rpc.call("group_names", args, options) as Promise<string[]>;
	}

	/** Whether the agent has made a model call (sessions.py's `_has_calls`): its harness has saved it then. */
	has_calls(args: HasCallsArgs, options: CallOptions = {}): Promise<boolean> {
		return this.rpc.call("has_calls", args, options) as Promise<boolean>;
	}

	/** The group ag runs a write of `group`'s under (groups.py's `runs_under`): `group` -- or, an agent on its own's
	 * (`self:<id>`), the group it left: ag keeps a log for the home's groups alone.
	 */
	runs_under(args: RunsUnderArgs, options: CallOptions = {}): Promise<string> {
		return this.rpc.call("runs_under", args, options) as Promise<string>;
	}

	/** The agents that changed a file under any of the directories since `since` (seconds), by the file's path from its
	 * directory: [{gatherer, channel, at, how}], each agent's latest change, the latest first (files.py's `writers`).
	 */
	writers(args: WritersArgs, options: CallOptions = {}): Promise<Record<string, Writer[]>> {
		return this.rpc.call("writers", args, options) as Promise<Record<string, Writer[]>>;
	}

	/** Every group and its agents (knowledge's home.py `home`), as the agent layer reads them, with no change of groups
	 * half made (the store's groups.py `settled`: one being made waited for, up to SETTLE_SECONDS): what the application
	 * folds its own records into -- its apps, where each sits and their notifications among them -- which a change of
	 * groups brings along once it has told the application. Then a name held for an agent's terminal is typed there, once
	 * its turn is over (`_renames_due`). Refused: the platform's database stayed locked (sqlite's OperationalError), the
	 * home not read now.
	 */
	home_agents(args: HomeAgentsArgs = {}, options: CallOptions = {}): Promise<HomeRead> {
		return this.rpc.call("home_agents", args, options) as Promise<HomeRead>;
	}

	/** How the home's changes are known, as the platform says when it starts */
	listening(args: ListeningArgs = {}, options: CallOptions = {}): Promise<string> {
		return this.rpc.call("listening", args, options) as Promise<string>;
	}

	/** The latest transient reply text for this agent, at once and as it changes: {live_reply}, null when there is none.
	 */
	live_replies(args: LiveRepliesArgs, options: CallOptions = {}): Promise<RpcFeed<Record<string, unknown>>> {
		return this.rpc.feed("live_replies", args, options) as Promise<RpcFeed<Record<string, unknown>>>;
	}

	/** The agent layer's hub's changes after version `since` (None: from now on), each as it comes, until it shuts down
	 * (rings.py's `RingsHub.rings`). Over parts with no hub of rings -- the log's calls alone -- none ever.
	 */
	rings(args: RingsArgs = {}, options: CallOptions = {}): Promise<RpcFeed<Ring>> {
		return this.rpc.feed("rings", args, options) as Promise<RpcFeed<Ring>>;
	}

	/** Nothing: where agents' `ag actors` reach the platform (the daemon: the newest application's) */
	serve_at(args: ServeAtArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("serve_at", args, options) as Promise<null>;
	}

	/** Nothing: the agent side stopped (listener, fallback, coordination, sessions). Over the socket the client's own: its
	 * connection ended, the daemon left running
	 */
	shutdown(args: ShutdownArgs = {}, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("shutdown", args, options) as Promise<null>;
	}

	/** The agents' part of a page with no server (knowledge's home.py `snapshot`): `home_agents`, every agent over time,
	 * its last read's contents. The application folds in its own (application_layer/server/views/home.py).
	 */
	snapshot(args: SnapshotArgs = {}, options: CallOptions = {}): Promise<Snapshot | null> {
		return this.rpc.call("snapshot", args, options) as Promise<Snapshot | null>;
	}

	/** What a new agent can start with: permission modes, terminals, harnesses */
	start_options(args: StartOptionsArgs = {}, options: CallOptions = {}): Promise<StartOptions> {
		return this.rpc.call("start_options", args, options) as Promise<StartOptions>;
	}

	/** Nothing: ag followed (its notifications, the fallback check, older tables made new, the first read). The daemon does
	 * it as it starts, and answers the call with nothing
	 */
	start_watching(args: StartWatchingArgs = {}, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("start_watching", args, options) as Promise<null>;
	}

	/** This connection attached: counted as the agent service's (a platform that stops the agent service with it stops it
	 * only when none is left), and -- its hello naming the services it answers -- called back from now on, once told, in
	 * order, what was called back while no application was connected (each `queue` call back). -> what the agent service
	 * says of itself then: `version`, how far its `rings` have gone (a platform's `rings` go on from there), `supervised`,
	 * `started`, `home`, `pid`.
	 */
	attach(args: AttachArgs = {}, options: CallOptions = {}): Promise<Attached> {
		return this.rpc.call("attach", args, options) as Promise<Attached>;
	}

	/** this connection no longer counted: how many others are left (a platform that stops the daemon with it, as the tests'
	 * do, stops it only when none is)
	 */
	leave(args: LeaveArgs = {}, options: CallOptions = {}): Promise<number> {
		return this.rpc.call("leave", args, options) as Promise<number>;
	}

	/** how far the agent side's `rings` have gone */
	version(args: VersionArgs = {}, options: CallOptions = {}): Promise<Version> {
		return this.rpc.call("version", args, options) as Promise<Version>;
	}

	/** one of the application's tool servers listed its tools to an agent (the server by its url), which the daemon keeps
	 * and answers `listed` from (Answered by nothing; told in order for each `url`.)
	 */
	listed(args: ListedArgs, options: CallOptions = {}): Promise<void> {
		return this.rpc.tell("listed", args, { key: args.url ?? undefined, ...options });
	}

	/** (10.31) What a look at each watch the lighthouse app keeps finds now, nothing done (service/watches.py's `looks`:
	 * what the agent service's own look at its table does): each one's group and whether its target was seen at work, as
	 * they are now; its target over -- `tell`, the status its watcher is told of (one over before, its watcher's box busy
	 * then: as it was then) -- or the watch ended by a move of its target or watcher (`moved`: what its watcher is told,
	 * in `told_in`). Each watch as the app keeps it: {id, group, watcher, target, note, created, seen_running, outcome}.
	 */
	watch_look(args: WatchLookArgs, options: CallOptions = {}): Promise<WatchesLooked> {
		return this.rpc.call("watch_look", args, options) as Promise<WatchesLooked>;
	}

	/** (10.31) A look's telling done, for a watch the lighthouse app keeps -- as the agent service tells its own: its
	 * target over (`tell`: its status), what it was asked, what it said last, the watcher's note; or the watch ended by a
	 * move (`moved`: the words, told in `told_in`). Typed into the watcher's terminal, a watch's news beside it. Not told
	 * -- `busy`, why -- where its box cannot take it now (nothing typed: told at a later look); `failed`, why, where it
	 * could not be told at all (as the agent service's own: not tried again).
	 */
	watch_tell(args: WatchTellArgs, options: CallOptions = {}): Promise<WatchTold> {
		return this.rpc.call("watch_tell", args, options) as Promise<WatchTold>;
	}

	/** (10.31) What a look at each subagent the lighthouse app keeps finds now, nothing done (service/actors.py's
	 * `subagent_looks`: what the agent service's own closing of subagents decides by): whether it has answered a turn its
	 * starter opened and is done -- not at work, nothing on its way to it, not opened again by the user since it was
	 * closed, its latest turn opened by its starter's message, with an answer. One closed, never run, or not run here: not
	 * listed. Whether the user touched it is the application's to say. `subagents`: {its id: its starter's}.
	 */
	subagents_look(args: SubagentsLookArgs, options: CallOptions = {}): Promise<SubagentsLooked> {
		return this.rpc.call("subagents_look", args, options) as Promise<SubagentsLooked>;
	}

	/** (10.31, for step 37.3b) The watches kept in the agent layer's table not yet told -- each {id, group, watcher,
	 * target, note (word for word), created, seen_running, outcome} -- for the lighthouse app to keep -- (10.32) (10.35)
	 * each marked handing as it is handed out, not looked at by the agent service until the app keeps it or HANDING_BOUND
	 * (120 s) passes, and `next`: the number after the highest any watch ever had here, so the app's numbers go on from
	 * it.
	 */
	watches_handover(args: WatchesHandoverArgs = {}, options: CallOptions = {}): Promise<WatchesHandedOver> {
		return this.rpc.call("watches_handover", args, options) as Promise<WatchesHandedOver>;
	}

	/** (10.31, for step 37.3b) The watches `ids`, handed over to the lighthouse app: no longer looked at here (their
	 * outcome `handed`). Those already told or handed: left as they are. -> the ids marked now.
	 */
	watches_handed(args: WatchesHandedArgs, options: CallOptions = {}): Promise<WatchesHanded> {
		return this.rpc.call("watches_handed", args, options) as Promise<WatchesHanded>;
	}

	/** (10.35, step 37.3b) The subagents open now not started to stay, and not touched by the user, for the lighthouse app
	 * to close once each has answered -- the agent service closes none itself from 37.3b on: {id, by, group} each, `by`
	 * its starter.
	 */
	subagents_handover(args: SubagentsHandoverArgs = {}, options: CallOptions = {}): Promise<SubagentsHandedOver> {
		return this.rpc.call("subagents_handover", args, options) as Promise<SubagentsHandedOver>;
	}

	/** (11.4, step 43 I5b) The Lighthouse instances of this home's server (LighthouseInstances): what an app instance's
	 * owner is read against.
	 */
	lighthouse_instances(args: LighthouseInstancesArgs = {}, options: CallOptions = {}): Promise<LighthouseInstances> {
		return this.rpc.call("lighthouse_instances", args, options) as Promise<LighthouseInstances>;
	}

	/** (11.4, step 43 I5b) `op` with `args`, asked of the Lighthouse instance `to`'s platform through the server's router
	 * (its call back `routed`), `wait` seconds at most: its answer, or its error. Refused, plainly: a whole home (no other
	 * instance), the router not reachable, that instance not running or not connected, or its connection ending before it
	 * answered (whether it was done then is not known).
	 */
	route(args: RouteArgs, options: CallOptions = {}): Promise<unknown> {
		return this.rpc.call("route", args, options) as Promise<unknown>;
	}
}

/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */
export const ERRORS = ["gone"] as const;

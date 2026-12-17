// context 2.1's client and types: GENERATED from lighthouse/agents/protocols/context.json by
// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is
// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).

import { type CallOptions, type ClientOptions, RpcClient, type RpcFeed } from "../../utils/rpc/client.ts";

export const INTERFACE = "context";
export const VERSION = "2.1";

/** properties by name: what the group's event types declare (the harness's `channel`, its `cwd`, ...); a request's are
 * on every event it inserts, and its read is made with them
 */
export type Properties = Record<string, unknown>;

/** an event, as a caller sends it (the interface's doc) */
export interface Event {
	/** a name of the group's event types, or a new one */
	type: string;
	/** stored and returned exactly as given */
	payload: unknown;
	/** stable: one sent again is a duplicate */
	id?: string | null;
	/** its cost, where the sender knows better than counting its text */
	tokens?: number | null;
	/** its readable text */
	text?: string | null;
	/** its own, beside the request's (which win) */
	properties?: Properties | null;
	[key: string]: unknown;
}

/** an item of a context: a stored event, as it was sent (`id`, `payload`; its size as stored, `tokens`, whether that is
 * the provider's count, `counted`, and under a basis `before_basis` or `opens_basis`), or the context manager's own
 * (`type` "ag": `name`, `text`, `made_id`)
 */
export interface Item {
	type: string;
	[key: string]: unknown;
}

/** a part of what the harness sends besides its messages: its system prompt, its tool definitions */
export interface PreamblePart {
	name: string;
	text: string;
}

/** the provider's count of a read's context: the call's input tokens, cached ones included */
export interface Measured {
	read_id: number;
	tokens: number;
}

/** a property an event type declares */
export interface PropertyDecl {
	name: string;
	required?: boolean;
	/** its values place a request in its lane: the harness's session */
	identifies?: boolean;
}

/** an event type, as a caller declares it */
export interface EventTypeDecl {
	name: string;
	properties?: PropertyDecl[] | null;
}

/** an event type of the group, its id with it */
export interface EventTypeOf {
	id: number | null;
	name: string;
	properties: PropertyDecl[];
}

/** a context made for a call: what `rewrite`, `context`, `compaction` and `read` answer */
export interface Read {
	/** what the model gets, in order; null: the harness sends its own messages */
	context?: Item[] | null;
	/** what it came to, in words (the group's server.log has it too) */
	note?: string;
	/** the read logged (none read only): what `measured` and `counted` name */
	read_id?: number | null;
	/** the context's size by the policy's count */
	tokens?: number | null;
	/** the size the policy keeps it under (null: none) */
	budget?: number | null;
	/** all the call sends by that count: every item, and the preamble */
	sent_tokens?: number | null;
	/** what it was built from (null: the history as it is) */
	basis?: unknown;
	/** the ids of the events given that the provider has not counted yet */
	uncounted?: string[] | null;
	/** the rows of the events it stored, and of those the harness had taken back and sends again: for a `withdraw` */
	inserted?: number[];
	/** why it failed (the log service down: nothing built); also how a hook's or a plugin's client that never raises says
	 * an rpc error
	 */
	error?: string;
	/** that rpc error's kind (lost, timeout, unavailable, ...), where a client turned one into this answer */
	error_kind?: string;
}

/** whether a count was recorded */
export interface Recorded {
	recorded?: boolean;
	error?: string;
	error_kind?: string;
}

/** how many events were withdrawn */
export interface Withdrawn {
	withdrawn?: number;
	error?: string;
	error_kind?: string;
}

/** how many of each size were found */
export interface Counted {
	events?: number;
	made?: number;
	preamble?: number;
	error?: string;
	error_kind?: string;
}

/** the events stored */
export interface Inserted {
	/** each event's row; null: stored already */
	rows?: (number | null)[];
	/** the row to respond to: the last event's, stored now or before */
	last?: number | null;
	/** the rows of those the harness had taken back and sends again */
	kept?: number[];
	error?: string;
	error_kind?: string;
}

/** an event's row */
export interface Located {
	row?: number | null;
	error?: string;
	error_kind?: string;
}

/** a stored event, as `latest` gives it */
export interface Stored {
	id: string | null;
	payload: unknown;
}

/** the events last stored */
export interface Latest {
	events?: Stored[];
	error?: string;
	error_kind?: string;
}

/** the group's event types */
export interface Types {
	event_types?: EventTypeOf[];
	error?: string;
	error_kind?: string;
}

/** an event type's id */
export interface TypeAdded {
	type_id?: number;
	error?: string;
	error_kind?: string;
}

/** a group set up, and what it is */
export interface Opened {
	group?: string;
	properties?: Properties;
	policy?: string;
	pollers?: unknown;
	config?: string;
	database?: string;
	error?: string;
	error_kind?: string;
}

/** what came of a build asked for, in the policy's words ({started}, {running}, {few}, {failed}, or {} for a policy that
 * does not build)
 */
export interface Built {
	error?: string;
	error_kind?: string;
	[key: string]: unknown;
}

/** the read a cut-off call is logged as */
export interface Gap {
	read_id?: number | null;
	error?: string;
	error_kind?: string;
}

/** the context model's answer to one prompt: its text ("" for none), the model it ran on, and why it gave none ("": it
 * answered)
 */
export interface Completed {
	text?: string;
	model?: string;
	error?: string;
	error_kind?: string;
}

/** whether a read ran in the session's lane, and was told */
export interface Stopped {
	stopped?: boolean;
	error?: string;
	error_kind?: string;
}

/** one change of the context side's databases, told after it committed -- that something was written, never what: a
 * follower reads that from the databases
 */
export interface Change {
	v?: number;
	group?: string | null;
	/** read, counts, open, build, tasks, boundary, events, llm, or a policy's own */
	what: string;
	properties?: Properties;
	row?: number | null;
	at?: number;
}

/** a task the policy segmented an agent's history into */
export interface Task {
	channel?: string;
	index: number;
	name: string | null;
	description: string | null;
	first_row: number | null;
	last_row: number | null;
	tokens: number | null;
	/** (reads) when its first event was stored */
	started?: number | null;
	/** (reads) when its last was */
	ended?: number | null;
}

/** a build of an agent's history */
export interface Build {
	build_id?: number;
	status?: string | null;
	reason?: string | null;
	started?: number | null;
	finished?: number | null;
	through_row?: number | null;
	error?: string | null;
	/** (tasks) its agent's user messages after the last row its builds went through */
	since?: number;
}

/** what the policy made of a group's history */
export interface Tasks {
	tasks: Task[];
	/** each agent's latest build of its own, by channel, with its user messages since */
	builds: Record<string, Build>;
}

/** one read of an agent's, as the read log keeps it */
export interface ReadOf {
	read_id: number;
	at: number | null;
	row_id: number | null;
	basis: unknown;
	est_tokens: number | null;
	real_tokens: number | null;
	limit_tokens: number | null;
	recorded_tokens: number | null;
	/** the context side's count of all it returned, by the sizes stored now */
	sent_tokens: number | null;
	/** the harness's preamble the call stated; null: none recorded */
	preamble_tokens: number | null;
	/** the tasks begun by then */
	tasks: number;
	/** its context came from another build than the read before */
	rebuild: boolean;
}

/** a boundary check: whether an event began a new task */
export interface Check {
	row_id: number;
	asked: number | null;
	decided: number | null;
	new_task: boolean | null;
	why: string | null;
}

/** an agent's model calls, as the context side keeps them */
export interface Reads {
	reads: ReadOf[];
	tasks: Task[];
	builds: Build[];
	checks: Check[];
	/** every item every read sent, added up by kind and name: {tokens, entries: [{group, name, items, tokens}],
	 * not_counted}
	 */
	usage: Record<string, unknown>;
	error?: string;
}

/** an item of a read's context, in order */
export interface ReadItem {
	position: number | null;
	group: string;
	name: string;
	tokens: number;
	row_id: number | null;
	made_id: number | null;
	at: number | null;
	text: string;
}

/** what one read put in the context */
export interface ReadItems {
	read_id: number;
	/** whether the read log has it */
	found: boolean;
	/** where the build the read was made from cut the history */
	cut: number | null;
	at: number | null;
	basis: unknown;
	real_tokens: number | null;
	items: ReadItem[];
	/** the harness's preamble the call stated */
	preamble: ReadItem[];
	error?: string;
}

/** rewrite's arguments. */
export interface RewriteArgs {
	group: string;
	/** each an Event (checked as it is stored); none: no context (the harness sends its own messages) */
	events?: unknown[] | null;
	properties?: Properties | null;
	/** the call's working directory: what its context sources are told */
	cwd?: string | null;
	/** a Measured */
	measured?: unknown | null;
	/** a positive integer; anything else is none */
	limit?: unknown | null;
	/** [PreamblePart]; parts with no name or text left out */
	preamble?: unknown | null;
	/** {pid, started}; anything else is none */
	process?: unknown | null;
	/** letters, digits, ., _ and -; anything else is none */
	run?: unknown | null;
	/** event type names */
	latest_types?: unknown | null;
}

/** context's arguments. */
export interface ContextArgs {
	group: string;
	/** each an Event (checked as it is stored); none: no context (the harness sends its own messages) */
	events?: unknown[] | null;
	properties?: Properties | null;
	cwd?: string | null;
	limit?: unknown | null;
	preamble?: unknown | null;
	latest_types?: unknown | null;
}

/** compaction's arguments. */
export interface CompactionArgs {
	group: string;
	/** each an Event (checked as it is stored); none: no context (the harness sends its own messages) */
	events?: unknown[] | null;
	properties?: Properties | null;
	cwd?: string | null;
	limit?: unknown | null;
	preamble?: unknown | null;
	latest_types?: unknown | null;
}

/** read's arguments. */
export interface ReadArgs {
	group: string;
	row: number;
	properties?: Properties | null;
	cwd?: string | null;
	limit?: unknown | null;
	process?: unknown | null;
	run?: unknown | null;
}

/** measured's arguments. */
export interface MeasuredArgs {
	group: string;
	read_id: number;
	tokens: number;
}

/** withdraw's arguments. */
export interface WithdrawArgs {
	group: string;
	rows: number[];
	properties?: Properties | null;
	read_id?: number | null;
}

/** counted's arguments. */
export interface CountedArgs {
	group: string;
	properties?: Properties | null;
	/** {event id: tokens} */
	counts?: unknown | null;
	/** {made_id: tokens} */
	made?: unknown | null;
	/** [{name, text, tokens}] */
	preamble_counts?: unknown | null;
	/** {read_id: tokens} */
	left_out?: unknown | null;
}

/** insert's arguments. */
export interface InsertArgs {
	group: string;
	events: unknown[];
	properties?: Properties | null;
	lane?: string | null;
}

/** insert_expected's arguments. */
export interface InsertExpectedArgs {
	group: string;
	event: unknown;
	/** {conversation, history, scope, listed, group, discard?, cancel_discard?} */
	expect: unknown;
	properties?: Properties | null;
	lane?: string | null;
}

/** locate's arguments. */
export interface LocateArgs {
	group: string;
	event_id: string;
	properties?: Properties | null;
}

/** latest's arguments. */
export interface LatestArgs {
	group: string;
	n: number;
	properties?: Properties | null;
	/** event type names */
	types?: unknown | null;
	/** event type names */
	counted?: unknown | null;
}

/** init's arguments. */
export interface InitArgs {
	group: string;
	/** [EventTypeDecl] */
	event_types?: unknown[] | null;
}

/** event_types's arguments. */
export interface EventTypesArgs {
	group: string;
}

/** add_event_type's arguments. */
export interface AddEventTypeArgs {
	group: string;
	name: string;
	/** [PropertyDecl] */
	properties?: unknown[] | null;
}

/** open's arguments. */
export interface OpenArgs {
	group: string;
	properties?: Properties | null;
}

/** build's arguments. */
export interface BuildArgs {
	group: string;
	properties?: Properties | null;
	/** an integer */
	min_messages?: unknown | null;
}

/** gap's arguments. */
export interface GapArgs {
	group: string;
	properties?: Properties | null;
	/** when the call was made, UTC, ISO */
	at?: unknown | null;
	process?: unknown | null;
	run?: unknown | null;
	/** the op it was (rewrite, read, compaction) */
	lost?: unknown | null;
}

/** complete's arguments. */
export interface CompleteArgs {
	group: string;
	prompt: string;
	system?: string;
	/** the call's name in the call log */
	purpose?: string;
	/** reasoning effort (low, medium, high, ...): the model's own when "" */
	effort?: string;
	/** how long the model has to answer */
	seconds?: number;
	properties?: Properties | null;
	job?: string | null;
}

/** hung_up's arguments. */
export interface HungUpArgs {
	group: string;
	properties?: Properties | null;
}

/** follow's arguments. */
export interface FollowArgs {
	hub?: string;
}

/** changed's arguments. */
export interface ChangedArgs {
	what: string;
	group?: string | null;
	properties?: Properties | null;
	row?: number | null;
	at?: number | null;
	v?: number;
	hub?: string;
}

/** tasks's arguments. */
export interface TasksArgs {
	group: string;
	agent?: string | null;
	agents?: string[] | null;
}

/** reads's arguments. */
export interface ReadsArgs {
	group: string;
	/** the agent: its conversation's channel */
	agent: string;
}

/** read_items's arguments. */
export interface ReadItemsArgs {
	group: string;
	read_id: number;
}

/** context's ops, typed, over client.ts's RpcClient: `ContextClient.connect(path)`, connected on its first call. A call
 * resolves with its answer, or rejects with an RpcError of the kind it is answered with.
 */
export class ContextClient {
	readonly rpc: RpcClient;

	constructor(rpc: RpcClient) {
		this.rpc = rpc;
	}

	static connect(path: string, options: ClientOptions = {}): ContextClient {
		return new ContextClient(new RpcClient(path, { ...options, interface: INTERFACE, version: VERSION }));
	}

	/** One model call: the events inserted, then the context read in response to the last -- or, a call that brings no
	 * event (all it sends restates what is stored: the call after it compacted mid-turn), to the conversation's newest
	 * stored event of `latest_types`. `measured`, an earlier read's count, is recorded first; `limit` is the harness's own
	 * limit for the call (where it compacts, or its window ends), in its provider's tokens, which the policy keeps under;
	 * `preamble` what the harness sends besides its messages, `process` ({pid, started}) the harness's process that made
	 * the call and `run` its run as its launcher named it, all kept with the read. A harness that counts the context
	 * exactly before sending it, and finds it over `budget`, reports that count (`measured`) and asks again. Never fails:
	 * a failure anywhere answers a null context.
	 */
	rewrite(args: RewriteArgs, options: CallOptions = {}): Promise<Read> {
		return this.rpc.call("rewrite", args, { key: args.group ?? undefined, ...options }) as Promise<Read>;
	}

	/** A rewrite's context, read only: the events inserted, then the context the next call would get is made, and nothing
	 * else changes -- nothing polled, no read logged, no build or check started (what the policy writes as it reads goes
	 * to copies of the tables it writes). For a side call (a prompt suggestion) that sees the context without being one.
	 */
	context(args: ContextArgs, options: CallOptions = {}): Promise<Read> {
		return this.rpc.call("context", args, { key: args.group ?? undefined, ...options }) as Promise<Read>;
	}

	/** The harness is compacting its own history (Claude Code's /compact): the events inserted, the policy builds -- a
	 * build that closes the running task and is adopted at the next read whatever its size -- and waits for it, until the
	 * harness hangs up; the context answered read only, for the compaction call.
	 */
	compaction(args: CompactionArgs, options: CallOptions = {}): Promise<Read> {
		return this.rpc.call("compaction", args, { key: args.group ?? undefined, ...options }) as Promise<Read>;
	}

	/** The context in response to the event of row `row`, read and logged. */
	read(args: ReadArgs, options: CallOptions = {}): Promise<Read> {
		return this.rpc.call("read", args, { key: args.group ?? undefined, ...options }) as Promise<Read>;
	}

	/** The provider's count of read `read_id`'s context: the call's input tokens, cached ones included, reported after the
	 * call (or counted exactly before it).
	 */
	measured(args: MeasuredArgs, options: CallOptions = {}): Promise<Recorded> {
		return this.rpc.call("measured", args, { key: args.group ?? undefined, ...options }) as Promise<Recorded>;
	}

	/** The harness took these events back (a call's `inserted`): it hung up on the call before the answer came, and does
	 * not send them again. Kept, but in no read and not in `latest`, until the harness sends one again (`insert` keeps
	 * it).
	 */
	withdraw(args: WithdrawArgs, options: CallOptions = {}): Promise<Withdrawn> {
		return this.rpc.call("withdraw", args, { key: args.group ?? undefined, ...options }) as Promise<Withdrawn>;
	}

	/** Sizes the model's provider counted after the fact (a harness that can ask it), in place of the tokenizer's: of the
	 * events with these ids (and properties), the made items, the preamble parts; and what the harness left out of a
	 * read's context before sending it, taken off the read's sent_tokens. What is not a whole number of tokens is left
	 * out.
	 */
	counted(args: CountedArgs, options: CallOptions = {}): Promise<Counted> {
		return this.rpc.call("counted", args, { key: args.group ?? undefined, ...options }) as Promise<Counted>;
	}

	/** Events stored as they are, each its row (null: stored already), the one to respond to (`last`), and the rows of
	 * those the harness had taken back and sends again (`kept`). `lane` "records": records no read depends on (a hook's of
	 * what it saw), in a lane of their own beside the session's.
	 */
	insert(args: InsertArgs, options: CallOptions = {}): Promise<Inserted> {
		return this.rpc.call("insert", args, { key: args.group ?? undefined, ...options }) as Promise<Inserted>;
	}

	/** One event stored as `insert` stores it, but only while what its caller checked still holds here (`expect`:
	 * {conversation, history, scope, listed, group}): the conversation -- its identifying properties, as the request's and
	 * the event's own name them; this history itself (a copy made anew, or its history made again, is another); this
	 * copy's membership as the history holds it (its scope, and the conversation listed where the caller found it listed);
	 * and the group its conversation is in (its latest `group` record's; with none, the group asked; null: not asked --
	 * its session is gone). Checked once the request runs, after its lane's wait, in the transaction that stores it:
	 * refused ({expectation: which}), nothing written, where one does not hold, and wherever this history cannot check it
	 * (the home's data no copy here, or its conversations not told apart yet). A precondition its caller asks for: it
	 * grants nothing. For an authorized discard, event=null and expect.discard set its durable barrier; afterwards only a
	 * session_discarded with that receipt id can pass the barrier. The caller obtains explicit server deletion evidence
	 * before sending that event. With event=null and expect.cancel_discard=true the matching barrier is lifted after the
	 * server confirms it rejected the discard. `lane` as `insert`'s.
	 */
	insert_expected(args: InsertExpectedArgs, options: CallOptions = {}): Promise<Inserted> {
		return this.rpc.call("insert_expected", args, { key: args.group ?? undefined, ...options }) as Promise<Inserted>;
	}

	/** The row of the event `event_id` with these properties. */
	locate(args: LocateArgs, options: CallOptions = {}): Promise<Located> {
		return this.rpc.call("locate", args, { key: args.group ?? undefined, ...options }) as Promise<Located>;
	}

	/** The `n` events last stored with exactly these identifying properties (of `types` alone, when given: the harness's
	 * conversation, not what its hook records besides), oldest first: where a harness that sends its whole history again,
	 * and gives its events ids of its own making, picks it up (the claude adaptor's Continuity). With `counted`, `n`
	 * counts those types alone, and every event of `types` since the oldest of them comes too (the harness's own notes); a
	 * `counted` that names no type is refused (Invalid: it would count nothing, and read the channel's whole history).
	 * Read only: no group set up for it.
	 */
	latest(args: LatestArgs, options: CallOptions = {}): Promise<Latest> {
		return this.rpc.call("latest", args, { key: args.group ?? undefined, ...options }) as Promise<Latest>;
	}

	/** The group set up, these event types added: its event types. */
	init(args: InitArgs, options: CallOptions = {}): Promise<Types> {
		return this.rpc.call("init", args, { key: args.group ?? undefined, ...options }) as Promise<Types>;
	}

	/** The group's event types. */
	event_types(args: EventTypesArgs, options: CallOptions = {}): Promise<Types> {
		return this.rpc.call("event_types", args, { key: args.group ?? undefined, ...options }) as Promise<Types>;
	}

	/** An event type added to the group (one it has: its properties added): its id. */
	add_event_type(args: AddEventTypeArgs, options: CallOptions = {}): Promise<TypeAdded> {
		return this.rpc.call("add_event_type", args, { key: args.group ?? undefined, ...options }) as Promise<TypeAdded>;
	}

	/** The group set up ahead of its calls: its policy, pollers and paths. */
	open(args: OpenArgs, options: CallOptions = {}): Promise<Opened> {
		return this.rpc.call("open", args, { key: args.group ?? undefined, ...options }) as Promise<Opened>;
	}

	/** A build a reader asked for (the policy's `request_build`): started in the background, not waited for -- once the
	 * agent has `min_messages` user messages since its last.
	 */
	build(args: BuildArgs, options: CallOptions = {}): Promise<Built> {
		return this.rpc.call("build", args, { key: args.group ?? undefined, ...options }) as Promise<Built>;
	}

	/** A call whose read was cut off -- the service, or the worker answering it, gone under it; the harness's own messages
	 * sent -- logged in the read log, as its client says once it can.
	 */
	gap(args: GapArgs, options: CallOptions = {}): Promise<Gap> {
		return this.rpc.call("gap", args, { key: args.group ?? undefined, ...options }) as Promise<Gap>;
	}

	/** The context model ([context.model]) asked once, as a policy asks it -- the agent service's history jobs: a summary,
	 * a skill, a memory -- as a job of the service's own, through the supervisor (its output in the home's
	 * logs/jobs/context-complete.log), and waited for: its answer. `properties` (an agent's `channel`) and `job` (the
	 * caller's name for it) are what the call is put to, named on its record in the call log. Stopped, the job with it,
	 * when its client hangs up or cancels, or once its `seconds` and a minute more are over (`error` "stopped"). Beside
	 * the lanes: a call of minutes holds up no read.
	 */
	complete(args: CompleteArgs, options: CallOptions = {}): Promise<Completed> {
		return this.rpc.call("complete", args, { key: args.group ?? undefined, ...options }) as Promise<Completed>;
	}

	/** The harness hung up on the call its session's read is for (its user stopped it: Esc): that read, if one runs in the
	 * session's lane now, stops waiting for work of its own in the background and answers with what it has -- the answer
	 * still comes, its `inserted` with it. Answered at once, beside the lanes; a read that has not begun is not touched
	 * (the harness says it again while it waits). A client that hangs up on a read, or cancels it, stops it the same way.
	 */
	hung_up(args: HungUpArgs, options: CallOptions = {}): Promise<Stopped> {
		return this.rpc.call("hung_up", args, { key: args.group ?? undefined, ...options }) as Promise<Stopped>;
	}

	/** The context side's change feed (lighthouse/agents/context/feed.py): each change told, after it committed, as it
	 * comes -- a read logged, its counts, a session claimed (execution's claims tell it:
	 * lighthouse/agents/execution/runtime/claims.py), the policy's builds, tasks and boundary checks, a context source's
	 * events, the context model's calls. A change lost (the service starting again) delays an update and never makes one
	 * wrong. Every follower and every change of a hub go to one worker (the hub is the header's key).
	 */
	follow(args: FollowArgs = {}, options: CallOptions = {}): Promise<RpcFeed<Change>> {
		return this.rpc.feed("follow", args, { key: args.hub ?? undefined, ...options }) as Promise<RpcFeed<Change>>;
	}

	/** One change told to the hub's followers (`follow`): what any process that writes the context side's databases says,
	 * after it committed -- and execution's claims, a session's holder changed ("open"). Answered by nothing.
	 */
	changed(args: ChangedArgs, options: CallOptions = {}): Promise<void> {
		return this.rpc.tell("changed", args, { key: args.hub ?? undefined, ...options });
	}

	/** What the policy made of a group's history: the tasks it segmented each agent's history into -- by agent and index --
	 * and each agent's latest build of its own, with its user messages since (a join is no build of its own). Of `agent`
	 * alone, with one; else of `agents` (the group's, as the caller knows them), and with neither of every channel kept.
	 * None of either for a group with nothing stored.
	 */
	tasks(args: TasksArgs, options: CallOptions = {}): Promise<Tasks> {
		return this.rpc.call("tasks", args, { key: args.group ?? undefined, ...options }) as Promise<Tasks>;
	}

	/** An agent's model calls, as the read log keeps them: each read's sizes -- the context side's count of what it sent
	 * (`sent_tokens`), the harness's preamble, its count at the call (`recorded_tokens`), the policy's (`est_tokens`), the
	 * provider's (`real_tokens`) -- and whether it was a rebuild; the agent's tasks, builds and boundary checks; every
	 * token it was sent, by kind.
	 */
	reads(args: ReadsArgs, options: CallOptions = {}): Promise<Reads> {
		return this.rpc.call("reads", args, { key: args.group ?? undefined, ...options }) as Promise<Reads>;
	}

	/** What read `read_id` put in the context, item by item in the order the model got them -- the agent's own events,
	 * verbatim (RECENT since the cut of the read's build, KEPT before it) and the context manager's own -- each one's
	 * group, name, size (the manager's count) and whole text; and the harness's preamble the call stated.
	 */
	read_items(args: ReadItemsArgs, options: CallOptions = {}): Promise<ReadItems> {
		return this.rpc.call("read_items", args, { key: args.group ?? undefined, ...options }) as Promise<ReadItems>;
	}
}

/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */
export const ERRORS = [] as const;

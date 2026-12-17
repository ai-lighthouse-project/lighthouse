// log 2.1's client and types: GENERATED from lighthouse/core/log/log.json by
// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is
// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).

import { type CallOptions, type ClientOptions, RpcClient, type RpcFeed } from "../../../../utils/rpc/client.ts";

export const INTERFACE = "log";
export const VERSION = "2.1";

/** a property an event type declares */
export interface PropertyDecl {
	name: string;
	required?: boolean;
	/** its values and the event's id identify a stored event */
	identifies?: boolean;
}

/** an event type, as a writer declares it */
export interface EventTypeDecl {
	name: string;
	properties?: PropertyDecl[] | null;
}

/** what `open` did */
export interface Opened {
	/** the file was made by this service (said once) */
	created: boolean;
}

/** the types declared */
export interface Declared {
	/** each type's id, by name */
	types: Record<string, number>;
	/** the properties added: a column of events (and of each table of `also`) each */
	new: string[];
}

/** the events stored */
export interface Inserted {
	/** each event's row, in the order given; null: stored already (or revived) */
	rows: (number | null)[];
	/** the rows of events withdrawn before and sent again: revived */
	kept: number[];
}

/** how many events were withdrawn now (not already) */
export interface Withdrawn {
	withdrawn: number;
}

/** how many events took the provider's count */
export interface Counted {
	events: number;
}

/** one stored event, whole */
export interface Body {
	row: number;
	type: string;
	event_id: string | null;
	payload_json: string;
	text: string | null;
	tokens: number | null;
	inserted_at: string;
	/** its properties that have a value */
	properties: Record<string, unknown>;
}

/** a page of rows, oldest first (each as `body` gives it, less payload_json) */
export interface Rows {
	rows: Record<string, unknown>[];
}

/** what one commit wrote, told to every follower after it committed: `kind` "rows" (stored: `row` the last, `first`,
 * `count`, their `properties`), "revived" and "withdrawn" (`rows`, `properties`), "counts" (`events`, `properties`),
 * "types" (`types`, `new`: the properties added); `tag` the writer's own words (`{"gatherer": group}`), `db` the
 * database
 */
export interface Change {
	kind: string;
	db: string;
	tag?: Record<string, unknown>;
	[key: string]: unknown;
}

export interface SyncAck {
	through: number;
}

export interface SyncEntry {
	position: number;
	instance: string;
	sequence: number;
	row: number;
}

export interface SyncPage {
	entries: SyncEntry[];
}

/** open's arguments. */
export interface OpenArgs {
	db: string;
	create?: boolean;
}

/** declare's arguments. */
export interface DeclareArgs {
	db: string;
	/** EventTypeDecl each (checked as they are stored) */
	types: unknown[];
	add?: unknown[];
	also?: unknown[];
	tag?: unknown;
}

/** insert's arguments. */
export interface InsertArgs {
	db: string;
	events: unknown[];
	tag?: unknown;
	add_types?: boolean;
	given?: unknown[];
	bulk?: boolean;
	create?: boolean;
}

/** withdraw's arguments. */
export interface WithdrawArgs {
	db: string;
	rows: unknown[];
	read_id?: unknown;
	properties?: unknown;
	tag?: unknown;
}

/** counts's arguments. */
export interface CountsArgs {
	db: string;
	counts: Record<string, unknown>;
	properties?: unknown;
	tag?: unknown;
}

/** body's arguments. */
export interface BodyArgs {
	db: string;
	row: unknown;
}

/** query's arguments. */
export interface QueryArgs {
	db: string;
	after?: unknown;
	types?: unknown;
	match?: unknown;
	limit?: unknown;
	withdrawn?: boolean;
}

/** follow's arguments. */
export interface FollowArgs {
}

/** stats's arguments. */
export interface StatsArgs {
}

/** sync_events's arguments. */
export interface SyncEventsArgs {
	db: string;
	instance: string;
	first: number;
	events: unknown[];
}

/** synced_events's arguments. */
export interface SyncedEventsArgs {
	db: string;
	after?: number;
	limit?: number;
}

/** log's ops, typed, over client.ts's RpcClient: `LogClient.connect(path)`, connected on its first call. A call resolves
 * with its answer, or rejects with an RpcError of the kind it is answered with.
 */
export class LogClient {
	readonly rpc: RpcClient;

	constructor(rpc: RpcClient) {
		this.rpc = rpc;
	}

	static connect(path: string, options: ClientOptions = {}): LogClient {
		return new LogClient(new RpcClient(path, { ...options, interface: INTERFACE, version: VERSION }));
	}

	/** The database's events side made or brought up to date (its tables, its index); with `create`, the file made where
	 * there is none -- else refused, "no database <path>".
	 */
	open(args: OpenArgs, options: CallOptions = {}): Promise<Opened> {
		return this.rpc.call("open", args, options) as Promise<Opened>;
	}

	/** Event types declared, in one transaction: each new property a column of events and of each table of `also` (the
	 * context side's tables that carry properties), the identity's index made again. `add`: properties given a column of
	 * their own, whatever type declares them.
	 */
	declare(args: DeclareArgs, options: CallOptions = {}): Promise<Declared> {
		return this.rpc.call("declare", args, options) as Promise<Declared>;
	}

	/** Events stored, in order, all or none (one refused, none is stored): each {"type_id" | "type", "id"?, "payload_json"
	 * | "payload", "text"?, "tokens"?, "properties"?, "at"?, "stored"?} -- unless stored already (the identity rule: its
	 * id and identifying properties), when one withdrawn is revived; `stored`: one its writer found stored (no payload
	 * sent: revived alone); `tokens` the writer's count (none: a rough one); `at` when it happened (now by default).
	 * `add_types`: a type not declared is, with the properties its events carry, and a property an event carries is
	 * declared on its type (all optional) but those of `given`, the request's own for all its events. `bulk`: a history
	 * loaded at once, nothing revived (duplicates skipped).
	 */
	insert(args: InsertArgs, options: CallOptions = {}): Promise<Inserted> {
		return this.rpc.call("insert", args, options) as Promise<Inserted>;
	}

	/** Stored events withdrawn (the harness took them back): those not withdrawn already. */
	withdraw(args: WithdrawArgs, options: CallOptions = {}): Promise<Withdrawn> {
		return this.rpc.call("withdraw", args, options) as Promise<Withdrawn>;
	}

	/** The provider's counts of events' sizes recorded ({event id: tokens}, of the events with those properties), each
	 * marked counted.
	 */
	counts(args: CountsArgs, options: CallOptions = {}): Promise<Counted> {
		return this.rpc.call("counts", args, options) as Promise<Counted>;
	}

	/** One stored event, whole, by its row. */
	body(args: BodyArgs, options: CallOptions = {}): Promise<Body> {
		return this.rpc.call("body", args, options) as Promise<Body>;
	}

	/** Raw paging: the rows after `after`, of those types (names), with those property values, oldest first, at most
	 * `limit` (5,000 at most); the withdrawn left out unless asked.
	 */
	query(args: QueryArgs, options: CallOptions = {}): Promise<Rows> {
		return this.rpc.call("query", args, options) as Promise<Rows>;
	}

	/** What is written, as it commits: a Change an item, each after its commit, until the follower hangs up -- or falls too
	 * far behind (10,000 changes), when the feed ends and it follows again, reading what it missed.
	 */
	follow(args: FollowArgs = {}, options: CallOptions = {}): Promise<RpcFeed<Change>> {
		return this.rpc.feed("follow", args, options) as Promise<RpcFeed<Change>>;
	}

	/** The service's counts since it started: commits, requests, events, the largest batch, the longest wait for the write
	 * lock, its slow waits and failures, follows; its databases, its followers, how long it has run.
	 */
	stats(args: StatsArgs = {}, options: CallOptions = {}): Promise<Record<string, unknown>> {
		return this.rpc.call("stats", args, options) as Promise<Record<string, unknown>>;
	}

	/** Commit consecutive owner events with stable instance and sequence identifiers. Types must already be declared. A
	 * replay returns the same acknowledgment.
	 */
	sync_events(args: SyncEventsArgs, options: CallOptions = {}): Promise<SyncAck> {
		return this.rpc.call("sync_events", args, options) as Promise<SyncAck>;
	}

	/** Owner-uploaded events in server acceptance order. Resume after the last position returned. Legacy inserts use the
	 * existing query feed.
	 */
	synced_events(args: SyncedEventsArgs, options: CallOptions = {}): Promise<SyncPage> {
		return this.rpc.call("synced_events", args, options) as Promise<SyncPage>;
	}
}

/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */
export const ERRORS = [] as const;

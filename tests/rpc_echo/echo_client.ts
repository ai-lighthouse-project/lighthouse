// echo 1.2's client and types: GENERATED from tests/rpc_echo/echo.json by
// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is
// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).

import { type CallOptions, type ClientOptions, RpcClient, type RpcFeed } from "../../lighthouse/utils/rpc/client.ts";

export const INTERFACE = "echo";
export const VERSION = "1.2";

/** a name */
export type Name = string;

/** a colour */
export type Color = "red" | "green";

/** a circle */
export interface Circle {
	tag: "circle";
	/** its radius */
	r: number;
	/** its colour, if it has one */
	color?: Color | null;
}

/** a square */
export interface Square {
	tag: "square";
	side: number;
}

/** a circle or a square */
export type Shape = Circle | Square;

/** a request as its server saw it */
export interface Seen {
	/** the process that answered it */
	pid: number;
	/** its pool's worker, if it is one */
	worker: number | null;
	key: string | null;
	lane: string | null;
	/** the asker's number of it */
	n: number;
	/** when it began (time.time()) */
	started: number;
	/** when it ended */
	ended: number;
}

/** how a wait ended */
export interface Stopped {
	/** whether its client hung up on it, or cancelled it */
	stopped: boolean;
	why: string;
	pid: number;
	worker: number | null;
}

/** add's arguments. */
export interface AddArgs {
	a: number;
	b?: number;
}

/** echo's arguments. */
export interface EchoArgs {
	data: unknown;
	key?: string | null;
	lane?: string | null;
}

/** record's arguments. */
export interface RecordArgs {
	key: string;
	n: number;
	lane?: string | null;
	hold?: number;
}

/** seen's arguments. */
export interface SeenArgs {
}

/** count's arguments. */
export interface CountArgs {
	n: number;
	every?: number;
}

/** wait's arguments. */
export interface WaitArgs {
	seconds: number;
	key?: string | null;
}

/** waits's arguments. */
export interface WaitsArgs {
}

/** note's arguments. */
export interface NoteArgs {
	text: string;
}

/** notes's arguments. */
export interface NotesArgs {
}

/** fail's arguments. */
export interface FailArgs {
	kind: string;
}

/** shape's arguments. */
export interface ShapeArgs {
	shape: Shape;
	name?: Name;
}

/** secret's arguments. */
export interface SecretArgs {
}

/** whoami's arguments. */
export interface WhoamiArgs {
	key?: string | null;
}

/** ask_back's arguments. */
export interface AskBackArgs {
	x: number;
}

/** echo's ops, typed, over client.ts's RpcClient: `EchoClient.connect(path)`, connected on its first call. A call
 * resolves with its answer, or rejects with an RpcError of the kind it is answered with.
 */
export class EchoClient {
	readonly rpc: RpcClient;

	constructor(rpc: RpcClient) {
		this.rpc = rpc;
	}

	static connect(path: string, options: ClientOptions = {}): EchoClient {
		return new EchoClient(new RpcClient(path, { ...options, interface: INTERFACE, version: VERSION }));
	}

	/** a + b */
	add(args: AddArgs, options: CallOptions = {}): Promise<number> {
		return this.rpc.call("add", args, options) as Promise<number>;
	}

	/** what it is given, back */
	echo(args: EchoArgs, options: CallOptions = {}): Promise<unknown> {
		return this.rpc.call("echo", args, { key: args.key ?? undefined, lane: args.lane ?? undefined, ...options }) as Promise<unknown>;
	}

	/** the request recorded in the order it ran, after `hold` seconds */
	record(args: RecordArgs, options: CallOptions = {}): Promise<Seen> {
		return this.rpc.call("record", args, { key: args.key ?? undefined, lane: args.lane ?? undefined, ...options }) as Promise<Seen>;
	}

	/** what `record` recorded, in the order each ran */
	seen(args: SeenArgs = {}, options: CallOptions = {}): Promise<Seen[]> {
		return this.rpc.call("seen", args, options) as Promise<Seen[]>;
	}

	/** 0 .. n-1, one every `every` seconds */
	count(args: CountArgs, options: CallOptions = {}): Promise<RpcFeed<number>> {
		return this.rpc.feed("count", args, options) as Promise<RpcFeed<number>>;
	}

	/** until its client hangs up on it or cancels it, or `seconds` have passed */
	wait(args: WaitArgs, options: CallOptions = {}): Promise<Stopped> {
		return this.rpc.call("wait", args, { key: args.key ?? undefined, ...options }) as Promise<Stopped>;
	}

	/** how each wait ended, in the order each did */
	waits(args: WaitsArgs = {}, options: CallOptions = {}): Promise<Stopped[]> {
		return this.rpc.call("waits", args, options) as Promise<Stopped[]>;
	}

	/** a note kept, answered by nothing */
	note(args: NoteArgs, options: CallOptions = {}): Promise<void> {
		return this.rpc.tell("note", args, options);
	}

	/** the notes kept */
	notes(args: NotesArgs = {}, options: CallOptions = {}): Promise<string[]> {
		return this.rpc.call("notes", args, options) as Promise<string[]>;
	}

	/** raises: its own error (busy), or another */
	fail(args: FailArgs, options: CallOptions = {}): Promise<null> {
		return this.rpc.call("fail", args, options) as Promise<null>;
	}

	/** the shape, back, its colour named */
	shape(args: ShapeArgs, options: CallOptions = {}): Promise<[Name, Shape]> {
		return this.rpc.call("shape", args, options) as Promise<[Name, Shape]>;
	}

	/** the test's alone */
	secret(args: SecretArgs = {}, options: CallOptions = {}): Promise<string> {
		return this.rpc.call("secret", args, options) as Promise<string>;
	}

	/** which process answers this key */
	whoami(args: WhoamiArgs = {}, options: CallOptions = {}): Promise<Seen> {
		return this.rpc.call("whoami", args, { key: args.key ?? undefined, ...options }) as Promise<Seen>;
	}

	/** the client asked back: its `double` of x */
	ask_back(args: AskBackArgs, options: CallOptions = {}): Promise<number> {
		return this.rpc.call("ask_back", args, options) as Promise<number>;
	}
}

/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */
export const ERRORS = ["busy"] as const;

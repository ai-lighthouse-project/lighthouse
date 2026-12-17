/**
 * The request protocol's client in plain TypeScript, for Node and Bun with no dependencies -- imported by its path, as
 * lighthouse/agents/execution/model_calls/reach.ts is, from a plugin running in a harness's own process (Python's: client.py,
 * aio.py; the frames, the hello and the answers: lighthouse/utils/rpc/__init__.py's doc).
 *
 *     const client = new RpcClient(path, { interface: "context", version: "1.0" });
 *     const value = await client.call("op", { ...args }, { key, lane, timeoutMs, signal });
 *     const feed = await client.feed("op", args);  for await (const item of feed) ...;  feed.cancel()
 *     await client.tell("op", args);  await client.ping();  client.close();
 *     new RpcClient(path, { handlers: { "app.titles": (args, asked) => ... } })   calls back answered
 *
 * It connects on its first call (within `connectMs`), says hello, and connects again on the next call once its
 * connection has ended (`reconnect`, by default; else that call rejects "lost"). Calls go side by side, each answered
 * by id. A call resolves with its answer's value, or rejects with an RpcError of the kind it is answered with: "lost"
 * where the connection ended first, "timeout" after `timeoutMs` (the request cancelled on the way), "cancelled" once
 * its `signal` is aborted (the request cancelled on the way: the server's request `stopped()`), "mismatch" where the
 * server refuses this client's interface or version. Each frame is a header line of JSON and then its body's
 * bytes, read into a buffer of their size.
 *
 * CALLS BACK (client.py's `handlers`): what the server asks of this client over its connection -- {id, op} and its
 * arguments, as a client asks a server -- answered by `handlers[op](args, asked)`: its value (a promise's, waited for)
 * the answer; an AsyncIterable a feed of its items; an RpcError thrown its error, of its kind, any other error kind
 * "error"; an op with no handler "invalid" (`no op 'x'`), as client.py's Answerer answers. `asked.signal` is aborted
 * once the server cancels the request ({cancel: id}) or the connection ends; a `tell` is answered by nothing. The
 * hello's own words -- the services it answers, say -- are `hello`'s. `ended()`: a promise of why the connection now
 * ended (what a client that keeps a connection open, as the platform's to the agent service, connects again on).
 */

import { type Socket, createConnection } from "node:net";

export const PROTOCOL = 1;
const CALL_WAIT_MS = 30_000;
const CONNECT_WAIT_MS = 2_000;
const HEADER_LIMIT = 1 << 16;
const EMPTY = Buffer.alloc(0);

export type Header = Record<string, unknown>;

export interface ClientOptions {
	/** the interface it speaks, and its version: the server refuses another */
	interface?: string;
	version?: string;
	/** the kind of caller it is, where the interface names kinds */
	caller?: string;
	/** more of its hello */
	hello?: Record<string, unknown>;
	/** how long a call waits for its answer, by default */
	timeoutMs?: number;
	/** how long a connection is tried for */
	connectMs?: number;
	/** connected again on a call after its connection ended (default true); false: such a call rejects "lost" */
	reconnect?: boolean;
	/** what it answers of what the server asks of it (calls back): op -> its handler (the file's doc) */
	handlers?: Record<string, Handler>;
}

/** A request of the server's being answered (a call back): its op, and a signal aborted once it is no longer wanted
 * (cancelled, or the connection gone). */
export interface Asked {
	op: string;
	id: unknown;
	signal: AbortSignal;
	/** the request is a tell: nothing is sent back */
	tell: boolean;
}

/** A call back's handler: its value, or a promise of it; an AsyncIterable for a feed. */
export type Handler = (args: Record<string, unknown>, asked: Asked) => unknown;

export interface CallOptions {
	key?: string;
	lane?: string;
	timeoutMs?: number;
	/** aborted: the call no longer wanted -- cancelled at the server, rejected "cancelled" (an answer that has come
	 * already stands) */
	signal?: AbortSignal;
}

/** A request refused or failed: its kind ("lost", "timeout", "mismatch", "invalid", "refused", ... or the
 * interface's own), its message and details. */
export class RpcError extends Error {
	readonly kind: string;
	readonly details: Record<string, unknown>;

	constructor(kind: string, message: string, details: Record<string, unknown> = {}) {
		super(message);
		this.name = "RpcError";
		this.kind = kind;
		this.details = details;
	}
}

type Message = { header: Header; body: Buffer };

/** A request's messages as they come: a call takes its first, a feed each. */
class Messages {
	private items: Message[] = [];
	private takers: ((m: Message) => void)[] = [];

	push(m: Message): void {
		const taker = this.takers.shift();
		if (taker) taker(m);
		else this.items.push(m);
	}

	next(): Promise<Message> {
		const m = this.items.shift();
		if (m) return Promise.resolve(m);
		return new Promise((resolve) => this.takers.push(resolve));
	}
}

function errorOf(header: Header): RpcError {
	const details = header.details && typeof header.details === "object" ? (header.details as Record<string, unknown>) : {};
	return new RpcError(String(header.error ?? "error"), String(header.message ?? header.error ?? "error"), details);
}

function valueOf(body: Buffer): unknown {
	return body.length ? JSON.parse(body.toString("utf8")) : null;
}

/** A feed's items as they come: `for await (const item of feed)`; `cancel()` when no longer wanted. */
export class RpcFeed<T> implements AsyncIterableIterator<T> {
	private client: RpcClient;
	private id: number;
	private messages: Messages;
	done = false;

	constructor(client: RpcClient, id: number, messages: Messages) {
		this.client = client;
		this.id = id;
		this.messages = messages;
	}

	[Symbol.asyncIterator](): AsyncIterableIterator<T> {
		return this;
	}

	async next(): Promise<IteratorResult<T>> {
		if (this.done) return { value: undefined, done: true };
		const { header, body } = await this.messages.next();
		if (header.item) return { value: valueOf(body) as T, done: false };
		this.done = true;
		this.client.forget(this.id);
		if ("error" in header) throw errorOf(header);
		return { value: undefined, done: true };
	}

	async return(): Promise<IteratorResult<T>> {
		this.cancel();
		return { value: undefined, done: true };
	}

	cancel(): void {
		if (this.done) return;
		this.done = true;
		this.client.cancel(this.id);
	}
}

/** A connection to a server (the file's doc). */
export class RpcClient {
	readonly path: string;
	readonly options: ClientOptions;
	server: Record<string, unknown> = {};
	private socket?: Socket;
	private connecting?: Promise<Socket>;
	private next = 1;
	private waiting = new Map<number, Messages>();
	private head: Buffer[] = [];
	private headLength = 0;
	private header?: Header;
	private body?: Buffer;
	private filled = 0;
	private answering = new Map<unknown, AbortController>();
	private connected = false;
	private ends: ((why: string) => void)[] = [];
	private why = "not connected yet";

	constructor(path: string, options: ClientOptions = {}) {
		this.path = path;
		this.options = options;
	}

	private hello(): Record<string, unknown> {
		const o = this.options;
		return {
			protocol: PROTOCOL,
			...(o.hello ?? {}),
			...(o.interface !== undefined ? { interface: o.interface } : {}),
			...(o.version !== undefined ? { version: o.version } : {}),
			...(o.caller !== undefined ? { caller: o.caller } : {}),
		};
	}

	/** Whether it is connected now (its hello answered, its connection not ended). */
	get isConnected(): boolean {
		return this.connected && !!this.socket && !this.socket.destroyed;
	}

	/** Why its connection now ended, once it has (at once where it is not connected). */
	ended(): Promise<string> {
		if (!this.isConnected) return Promise.resolve(this.why);
		return new Promise((resolve) => this.ends.push(resolve));
	}

	/** Its connection, made and said hello on where there is none. */
	connect(): Promise<Socket> {
		if (this.socket && !this.socket.destroyed) return Promise.resolve(this.socket);
		if (this.connecting) return this.connecting;
		if (this.options.reconnect === false && this.socket)
			return Promise.reject(new RpcError("lost", this.why));
		this.connecting = this.open().finally(() => {
			this.connecting = undefined;
		});
		return this.connecting;
	}

	private async open(): Promise<Socket> {
		const end = Date.now() + (this.options.connectMs ?? CONNECT_WAIT_MS);
		let socket: Socket | undefined;
		let why = "";
		while (!socket) {
			try {
				socket = await new Promise<Socket>((resolve, reject) => {
					const s = createConnection({ path: this.path });
					s.once("connect", () => {
						s.removeAllListeners("error");
						resolve(s);
					});
					s.once("error", reject);
				});
			} catch (err) {
				why = (err as Error).message;
				if (Date.now() >= end) throw new RpcError("lost", `nothing answers at ${this.path}: ${why}`);
				await new Promise((ok) => setTimeout(ok, 20));
			}
		}
		this.head = [];
		this.headLength = 0;
		this.header = undefined;
		this.body = undefined;
		socket.on("data", (chunk: Buffer) => this.take(socket, chunk));
		socket.on("error", () => {}); // its close answers what waits
		socket.once("close", () => this.lost(socket, `the connection to ${this.path} ended`));
		this.socket = socket;
		const id = this.next++;
		const messages = new Messages();
		this.waiting.set(id, messages);
		this.write(socket, { id, op: "hello" }, Buffer.from(JSON.stringify(this.hello())));
		const { header, body } = await messages.next();
		this.waiting.delete(id);
		if ("error" in header) {
			socket.destroy();
			throw errorOf(header);
		}
		this.server = (valueOf(body) ?? {}) as Record<string, unknown>;
		this.connected = true;
		return socket;
	}

	private write(socket: Socket, header: Header, body: Buffer = EMPTY): void {
		const line = Buffer.from(`${JSON.stringify(body.length ? { ...header, bytes: body.length } : header)}\n`);
		socket.cork();
		socket.write(line);
		if (body.length) socket.write(body);
		socket.uncork();
	}

	private take(socket: Socket, chunk: Buffer): void {
		if (socket !== this.socket) return;
		let at = 0;
		while (at < chunk.length) {
			if (this.body && this.header) {
				const n = Math.min(this.body.length - this.filled, chunk.length - at);
				chunk.copy(this.body, this.filled, at, at + n);
				this.filled += n;
				at += n;
				if (this.filled === this.body.length) {
					const header = this.header;
					const body = this.body;
					this.header = undefined;
					this.body = undefined;
					this.dispatch(socket, header, body);
				}
				continue;
			}
			const nl = chunk.indexOf(10, at);
			if (nl < 0) {
				this.head.push(chunk.subarray(at));
				this.headLength += chunk.length - at;
				if (this.headLength > HEADER_LIMIT) socket.destroy();
				return;
			}
			this.head.push(chunk.subarray(at, nl));
			const line = Buffer.concat(this.head).toString("utf8");
			this.head = [];
			this.headLength = 0;
			at = nl + 1;
			let header: Header;
			try {
				header = JSON.parse(line) as Header;
			} catch {
				socket.destroy();
				return;
			}
			const size = typeof header.bytes === "number" ? header.bytes : 0;
			if (size > 0) {
				this.header = header;
				this.body = Buffer.allocUnsafe(size);
				this.filled = 0;
			} else this.dispatch(socket, header, EMPTY);
		}
	}

	private dispatch(socket: Socket, header: Header, body: Buffer): void {
		if ("op" in header) {
			void this.answer(socket, header, body);
			return;
		}
		if ("cancel" in header) {
			this.answering.get(header.cancel)?.abort("cancelled");
			return;
		}
		const id = header.id as number;
		const messages = this.waiting.get(id);
		if (!messages) return; // (answered after it was given up on)
		if (!header.feed && !header.item) this.waiting.delete(id);
		messages.push({ header, body });
	}

	/** A request of the server's (a call back) answered by its handler (the file's doc). */
	private async answer(socket: Socket, header: Header, body: Buffer): Promise<void> {
		const id = header.id;
		const op = String(header.op);
		const tell = !!header.tell;
		const send = (h: Header, b: Buffer = EMPTY) => {
			if (!tell && socket === this.socket && !socket.destroyed) this.write(socket, h, b);
		};
		const handler = this.options.handlers?.[op];
		if (!handler) {
			send({ id, error: "invalid", message: `no op '${op}'` });
			return;
		}
		const control = new AbortController();
		this.answering.set(id, control);
		try {
			const args = valueOf(body) ?? {};
			if (typeof args !== "object" || Array.isArray(args)) throw new RpcError("invalid", `${op}: its arguments are an object`);
			const value = await handler(args as Record<string, unknown>, { op, id, signal: control.signal, tell });
			if (value && typeof value === "object" && Symbol.asyncIterator in value) {
				send({ id, feed: true });
				for await (const item of value as AsyncIterable<unknown>) {
					if (control.signal.aborted) break;
					send({ id, item: true }, Buffer.from(JSON.stringify(item ?? null)));
				}
				if (!control.signal.aborted) send({ id, end: true });
				return;
			}
			send({ id }, value === undefined || value === null ? EMPTY : Buffer.from(JSON.stringify(value)));
		} catch (err) {
			const e = err instanceof RpcError ? err : new RpcError("error", err instanceof Error ? err.message : String(err));
			send({ id, error: e.kind, message: e.message, ...(Object.keys(e.details).length ? { details: e.details } : {}) });
		} finally {
			this.answering.delete(id);
		}
	}

	private lost(socket: Socket, why: string): void {
		if (this.socket !== socket) return;
		this.why = why;
		this.connected = false;
		const answering = this.answering;
		this.answering = new Map();
		for (const control of answering.values()) control.abort("gone");
		const ends = this.ends;
		this.ends = [];
		for (const end of ends) end(why);
		if (this.options.reconnect !== false) this.socket = undefined;
		const waiting = this.waiting;
		this.waiting = new Map();
		for (const [id, messages] of waiting) messages.push({ header: { id, error: "lost", message: why }, body: EMPTY });
	}

	forget(id: number): void {
		this.waiting.delete(id);
	}

	cancel(id: number): void {
		this.waiting.delete(id);
		if (this.socket && !this.socket.destroyed) this.write(this.socket, { cancel: id });
	}

	private async ask(op: string, args: object, options: CallOptions, tell = false) {
		let socket = await this.connect();
		if (socket.destroyed || socket !== this.socket) socket = await this.connect(); // (closed meanwhile)
		if (socket.destroyed) throw new RpcError("lost", this.why);
		const id = this.next++;
		const header: Header = { id, op };
		if (options.key !== undefined) header.key = options.key;
		if (options.lane !== undefined) header.lane = options.lane;
		if (tell) header.tell = true;
		const messages = new Messages();
		if (!tell) this.waiting.set(id, messages);
		const body = args && Object.keys(args).length ? Buffer.from(JSON.stringify(args)) : EMPTY;
		this.write(socket, header, body);
		return { id, messages };
	}

	private async first(op: string, id: number, messages: Messages, options: CallOptions): Promise<Message> {
		const wait = options.timeoutMs ?? this.options.timeoutMs ?? CALL_WAIT_MS;
		let timer: ReturnType<typeof setTimeout> | undefined;
		const timeout = new Promise<Message>((resolve) => {
			timer = setTimeout(() => {
				this.cancel(id);
				resolve({ header: { id, error: "timeout", message: `${op}: no answer in ${wait} ms` }, body: EMPTY });
			}, wait);
		});
		const signal = options.signal;
		let abort: (() => void) | undefined;
		const aborted = new Promise<Message>((resolve) => {
			if (!signal) return;
			abort = () => {
				this.cancel(id);
				resolve({ header: { id, error: "cancelled", message: `${op}: cancelled` }, body: EMPTY });
			};
			if (signal.aborted) abort();
			else signal.addEventListener("abort", abort, { once: true });
		});
		try {
			return await Promise.race([messages.next(), timeout, aborted]);
		} finally {
			clearTimeout(timer);
			if (abort) signal?.removeEventListener("abort", abort);
		}
	}

	/** `op` asked with `args`: its answer's value (an RpcFeed where it answers with one). */
	async call(op: string, args: object = {}, options: CallOptions = {}): Promise<unknown> {
		if (options.signal?.aborted) throw new RpcError("cancelled", `${op}: cancelled`); // (never asked)
		const { id, messages } = await this.ask(op, args, options);
		const { header, body } = await this.first(op, id, messages, options);
		if (header.feed) return new RpcFeed<unknown>(this, id, messages);
		this.waiting.delete(id);
		if ("error" in header) throw errorOf(header);
		return valueOf(body);
	}

	/** `op` asked, answered by a feed. */
	async feed(op: string, args: object = {}, options: CallOptions = {}): Promise<RpcFeed<unknown>> {
		const got = await this.call(op, args, options);
		if (!(got instanceof RpcFeed)) throw new RpcError("invalid", `${op} answered no feed`);
		return got;
	}

	/** `op` asked, answered by nothing: resolved once it is written. */
	async tell(op: string, args: object = {}, options: CallOptions = {}): Promise<void> {
		await this.ask(op, args, options, true);
	}

	/** The server's hello, and that it answers. */
	async ping(options: CallOptions = {}): Promise<Record<string, unknown>> {
		return (await this.call("ping", {}, options)) as Record<string, unknown>;
	}

	/** Its connection closed: what waits rejects "lost". It connects again on a later call. */
	close(): void {
		const socket = this.socket;
		if (socket) {
			this.lost(socket, "closed by its client");
			socket.destroy();
		}
	}
}

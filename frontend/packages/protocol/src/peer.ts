// One end of a connection that speaks lighthouse_interface's protocol (protocol.py) -- an app's backend over its stdin and
// stdout, a panel over its WebSocket (/_lighthouse/ws) -- once its hellos are exchanged: requests and replies both ways,
// each by its id (this side's odd, or even), streams of items both ways, a stream cancelled, events told, every call and
// stream failed as the connection goes. What carries the messages (and their bytes: bytes.ts) is the transport's.
//
//   {id, call, args}                     a call: answered by {reply: id, value}, {reply: id, error: kind, message}, or
//                                        {reply: id, stream: true} then {stream: id, item}... and {stream: id, end: true}
//                                        (with error and message instead: failed) -- this side's `serve` answering
//                                        with a Streamed is so answered; the asker may send items on it too (a two-way
//                                        stream: the desktop link), the answering side's Incoming's `upstream`
//   {cancel: id}                         a stream (or a call) no longer wanted, by either side
//   {event: name, args}                  told, never answered (PeerOptions.event)
//   protocol.*                           the connection's own calls, answered whatever the side is: protocol.echo, a
//                                        two-way stream sending back each item it is sent until either side ends it
import { failure, type LighthouseError } from "./errors.ts";
import { makeHeldStream, makeStream, type LighthouseStream } from "./stream.ts";

/** A message: its JSON, its bytes in place. */
export type Message = Record<string, unknown>;

/** What a stream's items go to, once its reply says it is one (`opened` told then). */
export interface StreamTo {
  item: (v: unknown) => void;
  end: (error: Error | null) => boolean | void;
  opened?: () => void;
}

/** What `serve` answers a call with to answer it by a stream: its items, each sent as it comes (an iterable, or an async
 * one: a generator), then its end -- its failure, if the items throw; `cancel`, told when the asker cancels it or goes,
 * so a producer waiting on something can stop waiting. */
export class Streamed {
  readonly items: Iterable<unknown> | AsyncIterable<unknown>;
  readonly cancel: (() => void) | null;
  constructor(items: Iterable<unknown> | AsyncIterable<unknown>, cancel?: (() => void) | null) {
    this.items = items;
    this.cancel = cancel || null;
  }
}

/** A call of the other side's being answered: its id and call; whether the asker has cancelled it (or gone); and the
 * items the asker sends on it (a two-way stream), until it ends them or cancels. */
export interface Incoming {
  readonly id: number;
  readonly call: string;
  readonly cancelled: boolean;
  /** Settled once the asker cancels it, or goes. */
  readonly whenCancelled: Promise<void>;
  /** The asker's items, as each comes, until it ends them, cancels, or goes. One reader. */
  upstream(): AsyncIterable<unknown>;
}

export interface PeerOptions {
  /** Sends a message to the other side. */
  send(message: Message): void;
  /** Whether the connection is open now: a call made while it is not fails at once ("gone"). */
  open(): boolean;
  /** This side's first id: 1, its ids odd (a panel's, an app's); 2, even (Lighthouse's). */
  first: 1 | 2;
  /** The connection, as a failure names it: "the panel's connection". */
  what?: string;
  /** A call of the other side's (a handler's), answered: its value, a Streamed, or a failure (its `kind`, "error" if
   * none). */
  serve?(call: string, args: Record<string, unknown>, incoming: Incoming): Promise<unknown>;
  /** An event the other side told, in order. */
  event?(name: string, args: Record<string, unknown>): void;
  /** While it holds more than it has sent (a pipe full): a promise of when it no longer does, which a stream being
   * answered waits for between its items; null when it can take more now. */
  ready?(): Promise<void> | null;
}

interface Waiting {
  resolve: (v: unknown) => void;
  reject: (e: Error) => void;
  stream: StreamTo | null;
}

/** A call being answered: its upstream's items held for its one reader, and what its cancel stops. */
class IncomingCall implements Incoming {
  readonly id: number;
  readonly call: string;
  readonly whenCancelled: Promise<void>;
  #cancelled = false;
  #ended = false;
  #items: unknown[] = [];
  #wake: (() => void) | null = null;
  #settle: () => void = () => {};
  #stops: (() => void)[] = [];

  constructor(id: number, call: string) {
    this.id = id;
    this.call = call;
    this.whenCancelled = new Promise((resolve) => {
      this.#settle = resolve;
    });
  }
  get cancelled(): boolean {
    return this.#cancelled;
  }
  put(item: unknown): void {
    if (this.#ended) return;
    this.#items.push(item);
    this.#wake?.();
  }
  endUp(): void {
    this.#ended = true;
    this.#wake?.();
  }
  onCancel(fn: (() => void) | null): void {
    if (!fn) return;
    if (this.#cancelled) fn();
    else this.#stops.push(fn);
  }
  cancel(): void {
    if (this.#cancelled) return;
    this.#cancelled = true;
    this.endUp();
    this.#settle();
    for (const fn of this.#stops.splice(0)) {
      try {
        fn();
      } catch {
        // (a producer's trouble stopping is its own)
      }
    }
  }
  async *upstream(): AsyncGenerator<unknown> {
    for (;;) {
      if (this.#items.length) {
        yield this.#items.shift();
        continue;
      }
      if (this.#ended) return;
      await new Promise<void>((resolve) => {
        this.#wake = resolve;
      });
      this.#wake = null;
    }
  }
}

const kindOf = (e: unknown): string => (e ? (e as { kind?: string }).kind : "") || "error";
const messageOf = (e: unknown): string => String((e && (e as { message?: string }).message) || e);

/** (2026-12-10) What cancels a call this side asked (`request`'s `signal`): an AbortSignal's, as Node and the page
 * have it -- this package names no runtime's own. */
export interface CancelSignal {
  readonly aborted: boolean;
  addEventListener(type: "abort", listener: () => void, options?: { once?: boolean }): void;
  removeEventListener(type: "abort", listener: () => void): void;
}

export class Peer {
  readonly #o: PeerOptions;
  #seq: number;
  readonly #waiting = new Map<number, Waiting>();
  readonly #streams = new Map<number, StreamTo>();
  readonly #serving = new Map<number, IncomingCall>();

  constructor(options: PeerOptions) {
    this.#o = options;
    this.#seq = options.first - 2;
  }

  /** A call to the other side: its id, and its answer -- or, `stream`, its items to `stream` once its reply says it is
   * one (the answer then null). `refuse`: a failure to give it instead of sending it, if any. */
  ask(
    name: string,
    args?: Record<string, unknown> | null,
    stream?: StreamTo | null,
    refuse?: () => LighthouseError | null,
  ): { id: number; promise: Promise<unknown> } {
    const id = (this.#seq += 2);
    const promise = new Promise<unknown>((resolve, reject) => {
      const refused = refuse ? refuse() : null;
      if (refused) return reject(refused);
      if (!this.#o.open()) return reject(failure("gone", `${name}: ${this.#o.what || "the connection"} is closed`));
      this.#waiting.set(id, { resolve, reject, stream: stream || null });
      this.#o.send({ id, call: name, args: args || {} });
    });
    return { id, promise };
  }

  /** A call answered by a stream, as a LighthouseStream: closed from this side, it is cancelled (if the connection is
   * still open). */
  stream<T = unknown>(
    name: string,
    args?: Record<string, unknown> | null,
    refuse?: () => LighthouseError | null,
  ): LighthouseStream<T> {
    return makeStream<T>((item, end) => {
      const { id, promise } = this.ask(name, args, { item: item as (v: unknown) => void, end }, refuse);
      promise.catch((e: Error) => end(e));
      return () => this.#cancel(id);
    });
  }

  /** A call whose answer is a value or a stream, as its reply says: {value}, or {id, stream} -- its items as they come,
   * those before it is first read held for it (closed from this side: cancelled), and items sent the other way on it
   * with `streamItem` (a two-way stream). */
  request(
    name: string,
    args?: Record<string, unknown> | null,
    signal?: CancelSignal | null,
  ): Promise<{ value: unknown } | { id: number; stream: LighthouseStream<unknown> }> {
    let streamed = false,
      to: StreamTo | null = null,
      id = 0;
    const stream = makeHeldStream<unknown>((item, end) => {
      to = { item, end, opened: () => (streamed = true) };
      return () => this.#cancel(id);
    });
    const asked = this.ask(name, args, to);
    id = asked.id;
    if (signal) this.#cancelOn(signal, id, name, asked.promise);
    return asked.promise.then((value) => (streamed ? { id, stream } : { value }));
  }

  /** (2026-12-10) A call this side asked, cancelled once `signal` aborts while its answer is awaited: the other side
   * told (`{cancel: id}`: its Incoming's `cancelled` set, as a stream's is) and the call failed "cancelled" here. Aborted
   * once it was answered, or never: nothing. */
  #cancelOn(signal: CancelSignal, id: number, name: string, answered: Promise<unknown>): void {
    const abort = () => {
      const w = this.#waiting.get(id);
      if (w === undefined) return;
      this.#cancel(id);
      w.reject(failure("cancelled", `${name}: cancelled`));
    };
    if (signal.aborted) return abort();
    signal.addEventListener("abort", abort, { once: true });
    const off = () => signal.removeEventListener("abort", abort);
    answered.then(off, off);
  }

  /** An item sent the other way on the stream `id` this side asked for (a two-way stream); `end`: its items over. */
  streamItem(id: number, item: unknown, end = false): void {
    if (!this.#o.open()) throw failure("gone", `${this.#o.what || "the connection"} is closed`);
    this.#o.send(end ? { stream: id, end: true } : { stream: id, item });
  }

  /** A stream this side asked for, no longer wanted: the other side told, unless it is gone. */
  #cancel(id: number): void {
    this.#streams.delete(id);
    this.#waiting.delete(id);
    if (this.#o.open()) this.#o.send({ cancel: id });
  }

  /** A message sent, unless the connection went meanwhile (nobody to tell it): whether it was. */
  #say(m: Message): boolean {
    if (!this.#o.open()) return false;
    this.#o.send(m);
    return true;
  }

  /** A message from the other side: a reply, a stream's item or end, a cancel, an event, or a call of its own (served,
   * and answered). */
  take(m: Message): void {
    if (m.reply !== undefined) {
      const id = Number(m.reply);
      const w = this.#waiting.get(id);
      if (!w) return;
      this.#waiting.delete(id);
      if (m.error) return w.reject(failure(String(m.error), m.message as string));
      if (m.stream && w.stream) {
        this.#streams.set(id, w.stream);
        w.stream.opened?.();
      }
      return w.resolve(m.stream ? null : m.value);
    }
    if (m.stream !== undefined) {
      const id = Number(m.stream);
      const s = this.#streams.get(id);
      if (s) {
        if ("item" in m) return void s.item(m.item);
        this.#streams.delete(id);
        return void s.end(m.error ? failure(String(m.error), m.message as string) : null);
      }
      const inc = this.#serving.get(id); // the asker's own items, on a stream this side answers
      if (inc) {
        if ("item" in m) inc.put(m.item);
        else inc.endUp();
      }
      return;
    }
    if (m.cancel !== undefined) {
      const id = Number(m.cancel);
      this.#serving.get(id)?.cancel();
      const s = this.#streams.get(id);
      if (s) {
        this.#streams.delete(id);
        s.end(null);
      }
      return;
    }
    if (m.event !== undefined) {
      this.#o.event?.(String(m.event), (m.args || {}) as Record<string, unknown>);
      return;
    }
    if (m.id !== undefined && m.call) this.#answer(Number(m.id), String(m.call), (m.args || {}) as Message);
  }

  #answer(id: number, call: string, args: Record<string, unknown>): void {
    const inc = new IncomingCall(id, call);
    this.#serving.set(id, inc);
    const serve = this.#o.serve || (() => Promise.reject(failure("not_found", `${call}: no such handler`)));
    let answer: Promise<unknown>;
    try {
      answer = call.startsWith("protocol.") ? this.#protocol(inc) : serve(call, args, inc);
    } catch (e) {
      answer = Promise.reject(e);
    }
    answer.then(
      (value) => {
        if (value instanceof Streamed) return this.#streamOut(inc, value);
        this.#serving.delete(id);
        try {
          this.#say({ reply: id, value: value === undefined ? null : value });
        } catch (e) {
          this.#say({ reply: id, error: "invalid", message: `${call}: its answer: ${messageOf(e)}` });
        }
      },
      (e: unknown) => {
        this.#serving.delete(id);
        this.#say({ reply: id, error: kindOf(e), message: messageOf(e) });
      },
    );
  }

  /** A call answered by a stream: its reply, then each item as it comes, until the items end (its end), throw (its
   * failure), or the asker cancels it or goes. */
  async #streamOut(inc: IncomingCall, streamed: Streamed): Promise<void> {
    inc.onCancel(streamed.cancel);
    const id = inc.id;
    try {
      if (inc.cancelled || !this.#say({ reply: id, stream: true })) return;
      for await (const item of streamed.items) {
        if (inc.cancelled || !this.#say({ stream: id, item })) return;
        const wait = this.#o.ready?.();
        if (wait) await wait;
      }
      if (!inc.cancelled) this.#say({ stream: id, end: true });
    } catch (e) {
      if (!inc.cancelled) this.#say({ stream: id, error: kindOf(e), message: `${inc.call}: ${messageOf(e)}` });
    } finally {
      this.#serving.delete(id);
    }
  }

  /** The connection's own calls (the module's doc). */
  #protocol(inc: IncomingCall): Promise<unknown> {
    if (inc.call === "protocol.echo") return Promise.resolve(new Streamed(inc.upstream()));
    return Promise.reject(failure("not_found", `${inc.call}: not a call of the protocol's`));
  }

  /** The connection gone (`why`): each call waiting and each stream failed so ("gone"), each one being answered
   * cancelled. */
  gone(why: string): void {
    const e = failure("gone", why);
    for (const w of this.#waiting.values()) w.reject(e);
    this.#waiting.clear();
    for (const s of this.#streams.values()) s.end(e);
    this.#streams.clear();
    for (const inc of this.#serving.values()) inc.cancel();
    this.#serving.clear();
  }
}

// A connection to Lighthouse over a WebSocket, speaking lighthouse_interface's protocol as an app's backend does over its
// stdin and stdout: what a panel's `lighthouse` opens to its own origin (/_lighthouse/ws: the panel kit's lighthouse.js), and
// what the page's own client opens to the page's (the compositor's core/lighthouse/lighthouse.ts) -- one implementation, so both
// reconnect alike. The socket is the caller's to make (a browser's WebSocket, Node's, a test's): this names none.
//
//   the hellos     its {"hello": {protocol, library}} first; the server's {"hello": {protocol, calls, conn, origin}} -- or
//                  {"hello": {protocol, refused}}, and closed -- before anything else
//   the messages   each a text frame of JSON; one holding bytes says "bytes": n, each bytes value in it {"$bytes":
//                  [offset, length]}, and the next frame, binary, is those n bytes (bytes.ts); requests and replies
//                  both ways, streams, cancel (peer.ts), this side's ids odd
//   reconnecting   once it goes, each call and stream it carried failed ("gone"), and it is opened again after 1 s,
//                  then 2, 4, ... at most 10 s between tries, until it opens: `opened` told each time, with its new id
import { namesBytes, pack, unpack } from "./bytes.ts";
import { compatible, PROTOCOL } from "./definition.ts";
import { failure } from "./errors.ts";
import { Peer, type Message, type PeerOptions } from "./peer.ts";
import { makeStream, type LighthouseStream } from "./stream.ts";

/** A WebSocket, as far as a connection uses one. */
export interface SocketLike {
  readonly readyState: number;
  binaryType: string;
  send(data: string | Uint8Array<ArrayBuffer>): void;
  close(code?: number): void;
  onopen: ((ev?: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev?: unknown) => void) | null;
}

export interface ConnectionOptions {
  /** A socket opened to the server: a new one each try. */
  socket(): SocketLike;
  /** What its hello says it is ("lighthouse-panel-kit"). */
  library: string;
  /** The connection, as a failure names it ("the panel's connection"). */
  what: string;
  /** Why it failed, when it closed before its hellos were exchanged. */
  refused?: string;
  /** Each time it opens (again), its hellos exchanged: its id, as the server names it. */
  opened?(conn: string): void | Promise<void>;
  /** It could not open, at its start: tried again (a word said, the kit's console.warn). */
  failed?(e: Error): void;
  /** It went, having been open: each call and stream it carried failed, and it is to be tried again. */
  gone?(): void;
  /** A call of the other side's (a handler's), answered. */
  serve?: PeerOptions["serve"];
}

/** The first wait before it is tried again, and the longest. */
export const RETRY = { first: 1000, most: 10000 } as const;
const OPEN = 1;

export class Connection {
  readonly peer: Peer;
  readonly #o: ConnectionOptions;
  #sock: SocketLike | null = null;
  #conn = "";
  #calls: string[] | null = null;
  #origin = "";
  #trying: Promise<unknown> | null = null; // a try under way: what a call made meanwhile waits for
  #timer: ReturnType<typeof setTimeout> | null = null;
  #ended = false;
  #started: Promise<void> | null = null;

  constructor(o: ConnectionOptions) {
    this.#o = o;
    this.peer = new Peer({
      send: (m) => this.#send(m),
      open: () => this.isOpen,
      first: 1,
      what: o.what,
      serve: o.serve,
    });
  }

  /** Whether it is open now, its hellos exchanged. */
  get isOpen(): boolean {
    return !!this.#sock && this.#sock.readyState === OPEN;
  }
  /** Its id, as the server names it ("" while it is not open). */
  get id(): string {
    return this.#conn;
  }
  /** The calls the server serves over it, as its hello says (null before the first). */
  get calls(): readonly string[] | null {
    return this.#calls;
  }
  /** The platform's own origin, as its hello says ("" before the first, or from a server that says none). */
  get origin(): string {
    return this.#origin;
  }

  #send(message: Message): void {
    const [value, blob] = pack(message);
    this.#sock!.send(JSON.stringify(value));
    if (blob) this.#sock!.send(blob as Uint8Array<ArrayBuffer>); // (pack's own: on an ArrayBuffer)
  }

  /** One try: its id once its hellos are exchanged; rejected when the server refuses it or it closes first. */
  connect(): Promise<string> {
    const tried = new Promise<string>((resolve, reject) => {
      const ws = this.#o.socket();
      ws.binaryType = "arraybuffer";
      let hello = false,
        held: Record<string, unknown> | null = null;
      ws.onopen = () => ws.send(JSON.stringify({ hello: { protocol: PROTOCOL, library: this.#o.library } }));
      ws.onmessage = (ev) => {
        let m: Record<string, unknown>;
        if (typeof ev.data !== "string") {
          // a message's bytes, after it
          if (!held) return;
          m = unpack(held, new Uint8Array(ev.data as ArrayBuffer));
          held = null;
        } else {
          try {
            m = JSON.parse(ev.data) as Record<string, unknown>;
          } catch {
            return;
          }
          if (m && m.bytes) {
            delete m.bytes;
            held = m;
            return;
          }
          if (namesBytes(ev.data)) m = unpack(m, new Uint8Array(0)); // its bytes all empty: no frame after it
        }
        if (!hello) {
          hello = true;
          const h = ((m && m.hello) || {}) as {
            refused?: string;
            protocol?: string;
            calls?: unknown;
            conn?: unknown;
            origin?: unknown;
          };
          if (h.refused || !compatible(h.protocol, PROTOCOL))
            return reject(new Error(h.refused || `the platform speaks protocol ${h.protocol}, this side ${PROTOCOL}`));
          if (this.#ended) {
            ws.close();
            return reject(failure("gone", `${this.#o.what} is closed`));
          }
          this.#sock = ws;
          this.#calls = Array.isArray(h.calls) ? h.calls.map(String) : null;
          this.#conn = String(h.conn || "");
          this.#origin = typeof h.origin === "string" ? h.origin : "";
          return resolve(this.#conn);
        }
        this.peer.take(m);
      };
      ws.onclose = () => {
        if (!hello) reject(new Error(this.#o.refused || `${this.#o.what} was refused`));
        if (this.#sock === ws) {
          this.#sock = null;
          this.#conn = "";
          this.peer.gone(`${this.#o.what} closed`);
          this.#o.gone?.();
          this.#again(RETRY.first);
        }
      };
    });
    const trying = (this.#trying = tried.finally(() => {
      if (this.#trying === trying) this.#trying = null;
    }));
    trying.catch(() => {});
    return tried;
  }

  /** Connected -- `opened` told -- and connected again whenever it goes: settled once the first try is over, whether
   * it opened (and `opened` ran) or it is to be tried again. Once: a second call is the first's. */
  start(): Promise<void> {
    if (!this.#started)
      this.#started = this.connect().then(
        (conn) => this.#opened(conn),
        (e: Error) => {
          this.#o.failed?.(e);
          this.#again(RETRY.first);
        },
      );
    return this.#started;
  }

  #opened(conn: string): void | Promise<void> {
    return this.#o.opened?.(conn);
  }

  /** Tried again in `ms`, then twice as long each time it fails, until it opens. */
  #again(ms: number): void {
    if (this.#ended) return;
    this.#timer = setTimeout(() => {
      this.#timer = null;
      if (this.#ended) return;
      this.connect().then(
        (conn) => this.#opened(conn),
        () => this.#again(Math.min(ms * 2, RETRY.most)),
      );
    }, ms);
  }

  /** A call over it, as the peer's `ask` -- but one made while it is being opened waits for that try first, rather
   * than failing at once ("gone") as one made while it is closed does. */
  ask(name: string, args?: Record<string, unknown> | null): Promise<unknown> {
    const t = this.#trying;
    return t
      ? t.then(this.#after, this.#after).then(() => this.peer.ask(name, args).promise)
      : this.peer.ask(name, args).promise;
  }

  /** A call answered by a stream, as the peer's `stream`, waiting as `ask` does. */
  stream<T = unknown>(name: string, args?: Record<string, unknown> | null): LighthouseStream<T> {
    const t = this.#trying;
    if (!t) return this.peer.stream<T>(name, args);
    return makeStream<T>((item, end) => {
      let inner: LighthouseStream<T> | null = null,
        closed = false;
      t.then(this.#after, this.#after).then(() => {
        if (closed) return;
        inner = this.peer.stream<T>(name, args).on(item);
        void inner.done.then((e) => end(e));
      });
      return () => {
        closed = true;
        inner?.close();
      };
    });
  }

  readonly #after = (): void => {};

  /** Closed for good: not tried again. */
  close(): void {
    this.#ended = true;
    if (this.#timer !== null) clearTimeout(this.#timer);
    this.#timer = null;
    const s = this.#sock;
    if (s) s.close();
  }
}

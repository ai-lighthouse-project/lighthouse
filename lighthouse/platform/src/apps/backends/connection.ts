// The apps' protocol over a backend's two ends, Lighthouse's side (lighthouse_interface's protocol.py's Connection; process.ts's
// module doc): a supervisor's process, its stdin and stdout over the supervisor's `stream` (supervised.ts); or (step
// 28) an app that connected, its WebSocket's messages whole (MessageEnds: connections/http/'s socket, dialed.ts).
// The app's hello read first, Lighthouse's sent after -- `refused` in it where the app speaks another major -- then
// requests both ways (@lighthouse/protocol's Peer, Lighthouse's ids even), each call the app makes served as it comes; the
// other side gone fails every call waiting ("gone"), ends every stream, cancels every stream being answered.
import type { Readable, Writable } from "node:stream";
import { failure, Peer, type LighthouseError, type Incoming, type Message } from "@lighthouse/protocol";
import { encode, LineReader } from "./pipe.ts";

let serials = 0; // each connection's number in this process: no other connection's (protocol.py's `serial`)

/** Seconds as Python's `{:g}` says them (1, 2.5, 0.1). */
export const g = (s: number): string => String(Number(s.toPrecision(6)));

/** A LighthouseError of `kind`. */
export const failed = (kind: string, message: string): LighthouseError => failure(kind, message);

/** What a connection reads and writes: one socket both ways (a supervisor's `stream`), or a readable and a writable
 * apart; `close`, how it lets go of them (none: its output ended). */
export interface Ends {
  input: Readable;
  output: Writable;
  close?: () => void;
}

/** (step 28) Ends that carry whole messages, their bytes in place (a connected app's WebSocket): `send` one, as it is
 * (Error: not something they carry); `hold`, what comes in handed to `take` from now on, and their end to `ended`;
 * `close`, let go of. */
export interface MessageEnds {
  send(m: Message): void;
  hold(take: (m: Message) => void, ended: (why: string) => void): void;
  close(): void;
}

/** Lighthouse's hello, or how to make it from the app's (a connected app's: its calls are known once its hello says who it
 * is). */
export type Mine = Record<string, unknown> | ((theirs: Record<string, unknown>) => Record<string, unknown>);

/** Why a side speaking protocol `mine` can't work with one speaking `theirs` (protocol.py's `refusal`); null: it can.
 * */
export function refusal(mine: string, theirs: unknown, who: string, me: string): string | null {
  const first = String(theirs ?? "").split(".", 1)[0];
  if (/^\s*[+-]?\d+\s*$/.test(first) && Number(first) === Number(mine.split(".")[0])) return null;
  return (
    `${who} speaks Lighthouse's app protocol ${theirs || "(none)"} and ${me} speaks ${mine}: a different major ` +
    `version, so they refuse each other. Update whichever is older (the platform, or the app's lighthouse_app).`
  );
}

/** What a call of the app's is served with: its name, its arguments, the call being answered, and the connection's
 * number (its `serial`: a process restarted is another). */
export type Serve = (
  call: string,
  args: Record<string, unknown>,
  incoming: Incoming,
  serial: number,
) => Promise<unknown>;

/** The app's process's connection (module doc): Lighthouse's side of protocol.py's Connection. */
export class Connection {
  readonly serial = ++serials;
  readonly name: string;
  readonly peer: Peer;
  closed = false;
  why = "";
  /** the app's hello, once read */
  theirs: Record<string, unknown> | null = null;
  private io: Ends | MessageEnds;
  private hello: { resolve: (m: Message) => void; reject: (e: Error) => void } | null = null;
  /** a reattach's: what the app sends before its hello again (its attachment before's) passed over */
  private skipping = false;
  private ends: ((why: string) => void)[] = [];

  constructor(io: Ends | MessageEnds, name: string, serve: Serve) {
    this.io = io;
    this.name = name;
    this.peer = new Peer({
      send: (m) => this.write(m),
      open: () => !this.closed,
      first: 2,
      what: name,
      serve: (call, args, incoming) => serve(call, args, incoming, this.serial),
      ready: () => this.drained(),
    });
    if ("hold" in io) {
      io.hold(
        (m) => {
          if (!this.closed) this.take(m);
        },
        (why) => this.lost(why),
      );
      return;
    }
    const reader = new LineReader();
    io.input.on("data", (chunk: Buffer) => {
      if (this.closed) return;
      let got: Message[];
      try {
        got = reader.push(new Uint8Array(chunk.buffer, chunk.byteOffset, chunk.length));
      } catch (err) {
        this.lost(`the other side broke the protocol: ${(err as Error).message}`);
        return;
      }
      for (const m of got) this.take(m);
    });
    io.input.on("end", () => this.lost("the other side ended"));
    io.input.on("close", () => this.lost("the other side ended"));
    io.input.on("error", (err) => this.lost(`its input failed: ${err.message}`));
    io.output.on("error", () => {}); // (a write to a process gone: its end is told by its output's)
    io.input.resume(); // (a supervisor's stream comes paused: what it was sent after its answer kept for here)
  }

  private take(m: Message): void {
    if (this.hello) {
      if (this.skipping && !(m.hello && typeof m.hello === "object")) return; // (the attachment before's: passed over)
      const h = this.hello;
      this.hello = null;
      this.skipping = false;
      if (!m.hello || typeof m.hello !== "object") {
        this.lost("its first message was not a hello");
        h.reject(
          failed("invalid", `${this.name}: its first message was not a hello: ${JSON.stringify(m).slice(0, 200)}`),
        );
        return;
      }
      h.resolve(m);
      return;
    }
    if (!this.theirs) return; // (before its hello was asked for: nothing reads it)
    try {
      this.peer.take(m);
    } catch (err) {
      process.stderr.write(`${(err as Error).stack ?? err}\n`); // one message's trouble ends nothing
    }
  }

  private write(m: Message): void {
    if (this.closed) throw failed("gone", `${this.name} is closed (${this.why})`);
    if ("hold" in this.io) {
      try {
        this.io.send(m);
      } catch (err) {
        throw failed("invalid", `not something the protocol carries: ${(err as Error).message}`);
      }
      return;
    }
    let bytes: Uint8Array;
    try {
      bytes = encode(m);
    } catch (err) {
      throw failed("invalid", `not something the protocol carries: ${(err as Error).message}`);
    }
    this.io.output.write(bytes);
  }

  /** A message sent as it is, outside any request (a supervised backend's gate: supervised.ts's OPEN). */
  send(m: Message): void {
    this.write(m);
  }

  private drained(): Promise<void> | null {
    if ("hold" in this.io) return null; // (a socket's: its frames queued in order, none held back)
    const s = this.io.output;
    if (!s.writableNeedDrain) return null;
    return new Promise((resolve) => {
      const done = () => {
        s.off("drain", done);
        s.off("close", done);
        resolve();
      };
      s.once("drain", done);
      s.once("close", done);
    });
  }

  /** The hellos, Lighthouse's side (protocol.py's `exchange(first=False)`): the app's read, `check` reading it -- what it
   * says is why the app is refused, sent in Lighthouse's hello as `refused` -> the app's hello. `mine` may be made from the
   * app's hello, after `check` (a connected app's calls). A LighthouseError: refused, gone (it ended before saying hello),
   * invalid. */
  exchange(mine: Mine, check: (theirs: Record<string, unknown>) => string | null): Promise<Record<string, unknown>> {
    return new Promise<Message>((resolve, reject) => {
      if (this.closed) return reject(failed("gone", `${this.name}: it ended before saying hello`));
      this.hello = { resolve, reject };
      this.ends.push(() => {
        if (this.hello === null) return;
        this.hello = null;
        reject(failed("gone", `${this.name}: it ended before saying hello`));
      });
    }).then((m) => {
      const theirs = m.hello as Record<string, unknown>;
      const said = check(theirs);
      const ours = typeof mine === "function" ? (said ? {} : mine(theirs)) : mine;
      this.write({ hello: { ...ours, ...(said ? { refused: said } : {}) } });
      if (said) {
        this.lost(said);
        throw failed("refused", said);
      }
      this.theirs = theirs;
      return theirs;
    });
  }

  /** The hellos of a REATTACH (DESIGN.md, step 23, 6), Lighthouse's side: a process that said its hello to an attachment
   * before, attached again by a new stream -- Lighthouse's hello sent first, `{"hello": {...mine, "reattach": true}}`,
   * then the app's hello again read (whatever comes before it, the attachment before's, passed over), `check` reading
   * it; `refused` in it, the app's refusal -> the app's hello. A LighthouseError: refused, gone. Only an app whose first
   * hello said `"reattach": true` is reattached (supervised.ts): any other is restarted. */
  reattach(
    mine: Record<string, unknown>,
    check: (theirs: Record<string, unknown>) => string | null,
  ): Promise<Record<string, unknown>> {
    return new Promise<Message>((resolve, reject) => {
      if (this.closed) return reject(failed("gone", `${this.name}: it ended before saying hello again`));
      this.hello = { resolve, reject };
      this.skipping = true;
      this.ends.push(() => {
        if (this.hello === null) return;
        this.hello = null;
        reject(failed("gone", `${this.name}: it ended before saying hello again`));
      });
      this.write({ hello: { ...mine, reattach: true } });
    }).then((m) => {
      const theirs = m.hello as Record<string, unknown>;
      const said = typeof theirs.refused === "string" && theirs.refused ? theirs.refused : check(theirs);
      if (said) {
        this.lost(said);
        throw failed("refused", said);
      }
      this.theirs = theirs;
      return theirs;
    });
  }

  /** `call` asked of the app with `args`: its value, or {id, stream} (a stream); a LighthouseError of its failure, or
   * "timeout" after `timeout` seconds with no answer (the request cancelled); (2026-12-10) "cancelled" once `signal`
   * aborts before its answer, the app told to cancel it (its handler's `caller.cancelled`). */
  async request(
    call: string,
    args: Record<string, unknown>,
    timeout: number | null,
    signal?: AbortSignal,
  ): Promise<{ value: unknown } | { id: number; stream: AsyncIterable<unknown> & { close(): void } }> {
    if (this.closed) throw failed("gone", `${call}: ${this.name} is closed (${this.why})`);
    const asked = this.peer.request(call, args, signal);
    if (timeout === null) return asked as never;
    let timer: NodeJS.Timeout | undefined;
    const late = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(failed("timeout", `${call}: no answer within ${g(timeout)} s`)), timeout * 1000);
    });
    try {
      return (await Promise.race([asked, late])) as never;
    } finally {
      clearTimeout(timer);
    }
  }

  /** Over from this side: the app sees its input end, every call waiting here fails ("gone"). */
  close(): void {
    this.lost("closed by this side");
  }

  /** Told once it ends (now, if it has). */
  onEnd(fn: (why: string) => void): void {
    if (this.closed) fn(this.why);
    else this.ends.push(fn);
  }

  private lost(why: string): void {
    if (this.closed) return;
    this.closed = true;
    this.why = why;
    this.peer.gone(`${this.name}: ${why}`);
    try {
      if ("hold" in this.io) this.io.close();
      else if (this.io.close) this.io.close();
      else this.io.output.end();
    } catch {
      // (closed already)
    }
    for (const fn of this.ends.splice(0)) {
      try {
        fn(why);
      } catch {
        // (its own)
      }
    }
  }
}
